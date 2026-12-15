"""《邮往直前》(YouWang) FastAPI 主服务入口"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from .config import API_PUBLIC_BASE
from .database import _default_schedule_for_campus, db_session, init_db, seed_demo_user_if_needed
from .engine.campus_graph import campus_registry, hhmm_to_minutes, minutes_to_hhmm
from .engine.recommender import compute_recommendations
from .engine.timemap import estimate_poi_wait, record_crowd_feedback
from .schemas import (
    ActivateTemplateRequest,
    CrowdReportRequest,
    CustomTaskRequest,
    DismissTaskRequest,
    ExecutionFinishRequest,
    ExecutionStartRequest,
    RecommendRequest,
    RecommendResponse,
    ResolveConflictRequest,
    ScheduleImportRequest,
    ScheduleTextImportRequest,
    TelemetryBatchRequest,
    UpdateUserRequest,
    UserProfileResponse,
    WxLoginRequest,
)
from .services.ical_service import build_ics_calendar
from .services.llm_parser import (
    detect_live_gap_status,
    detect_schedule_conflicts,
    extract_daily_gaps,
    parse_schedule_text,
    parse_task_async,
    parse_task_with_rules,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="邮往直前 (YouWang) 校园碎片时段智能推荐后端",
    version="1.0.0",
    description="基于时间—空间—任务三元匹配的北邮校园碎片时段推荐系统 MVP 后端服务",
    lifespan=lifespan,
)

# 允许微信开发者工具与本地调试跨域访问
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "youwang-backend",
        "campuses": campus_registry.list_campuses(),
    }


@app.get("/api/v1/campuses/{campus_code}/nodes")
def get_campus_nodes(campus_code: str):
    graph = campus_registry.get(campus_code.upper())
    return {
        "campus_code": graph.campus_code,
        "campus_name": graph.campus_name,
        "nodes": graph.list_buildings(),
    }


@app.post("/api/v1/auth/wx-login", response_model=UserProfileResponse)
def wx_login(req: WxLoginRequest):
    openid_hash = hashlib.sha256(req.code.encode("utf-8")).hexdigest()[:24]
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE openid_hash = ?", (openid_hash,)
        ).fetchone()
        if row is None:
            user_id = f"u_{uuid.uuid4().hex[:10]}"
            cal_token = secrets.token_urlsafe(12)
            # 演示账号默认分配到 TREATMENT，其他用户可按哈希 50/50 分流
            ab_group = "TREATMENT" if "demo" in req.code.lower() else (
                "TREATMENT" if int(openid_hash[:4], 16) % 2 == 0 else "CONTROL"
            )
            default_dorm = "SHAHE_DORM_YANBEI" if req.campus_code == "SHAHE" else "BENBU_DORM"
            conn.execute(
                """
                INSERT INTO users (id, openid_hash, nickname, campus_code, default_dorm_node, ab_group, calendar_token, category_weights, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, '{}', ?)
                """,
                (
                    user_id,
                    openid_hash,
                    req.nickname,
                    req.campus_code,
                    default_dorm,
                    ab_group,
                    cal_token,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            seed_demo_user_if_needed(conn, user_id, req.campus_code)
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    return UserProfileResponse(
        user_id=row["id"],
        nickname=row["nickname"],
        campus_code=row["campus_code"],
        default_dorm_node=row["default_dorm_node"],
        ab_group=row["ab_group"],
        walk_speed_factor=float(row["walk_speed_factor"] or 1.0),
        calendar_token=row["calendar_token"],
        ics_subscribe_url=f"{API_PUBLIC_BASE}/api/v1/calendar/{row['calendar_token']}.ics",
    )


@app.patch("/api/v1/users/{user_id}", response_model=UserProfileResponse)
def update_user_profile(user_id: str, req: UpdateUserRequest):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="用户不存在")
        new_campus = req.campus_code or row["campus_code"]
        new_dorm = req.default_dorm_node or (
            "SHAHE_DORM_YANBEI" if new_campus == "SHAHE" else "BENBU_DORM"
        )
        new_ab = req.ab_group or row["ab_group"]
        new_speed = float(req.walk_speed_factor) if req.walk_speed_factor is not None else float(row["walk_speed_factor"] or 1.0)
        conn.execute(
            "UPDATE users SET campus_code = ?, default_dorm_node = ?, ab_group = ?, walk_speed_factor = ? WHERE id = ?",
            (new_campus, new_dorm, new_ab, new_speed, user_id),
        )
        # 切换校区时如果课表仍属于旧校区，自动刷入新校区演示课表方便体验
        if req.campus_code and req.campus_code != row["campus_code"]:
            conn.execute("DELETE FROM schedule_slots WHERE user_id = ?", (user_id,))
            for slot in _default_schedule_for_campus(new_campus):
                conn.execute(
                    """
                    INSERT INTO schedule_slots (user_id, weekday, active_weeks, course_name, start_time, end_time, building_node_id, floor, course_intensity)
                    VALUES (?, ?, '1-16', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        slot["weekday"],
                        slot["course_name"],
                        slot["start_time"],
                        slot["end_time"],
                        slot["building_node_id"],
                        slot["floor"],
                        slot["course_intensity"],
                    ),
                )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    return UserProfileResponse(
        user_id=updated["id"],
        nickname=updated["nickname"],
        campus_code=updated["campus_code"],
        default_dorm_node=updated["default_dorm_node"],
        ab_group=updated["ab_group"],
        walk_speed_factor=float(updated["walk_speed_factor"] or 1.0),
        calendar_token=updated["calendar_token"],
        ics_subscribe_url=f"{API_PUBLIC_BASE}/api/v1/calendar/{updated['calendar_token']}.ics",
    )


@app.get("/api/v1/users/{user_id}/stats")
def get_user_weekly_stats(user_id: str):
    """正向激励战绩条：统计本周抢回的碎片分钟数、完成任务数与少走冤枉路米数"""
    with db_session() as conn:
        done_rows = conn.execute(
            "SELECT est_duration_min FROM user_tasks WHERE user_id = ? AND status = 'DONE'",
            (user_id,),
        ).fetchall()
        comp_logs = conn.execute(
            "SELECT payload FROM event_logs WHERE user_id = ? AND event_type = 'TASK_COMPLETE'",
            (user_id,),
        ).fetchall()

    completed_count = max(len(done_rows), len(comp_logs))
    reclaimed_min = sum(int(r["est_duration_min"] or 6) for r in done_rows)
    if len(comp_logs) > len(done_rows):
        reclaimed_min += (len(comp_logs) - len(done_rows)) * 8
    saved_detour_m = completed_count * 185  # 结合仿真均值，每次顺路决策约少绕路 185 米

    return {
        "completed_count": completed_count,
        "reclaimed_minutes": reclaimed_min,
        "saved_detour_meters": saved_detour_m,
    }


@app.post("/api/v1/schedule/import-text")
def import_schedule_text(req: ScheduleTextImportRequest):
    """10秒真课表导入：支持 WakeUp 导出 JSON 或逐行中文课表文本"""
    parsed_slots = parse_schedule_text(req.raw_text, req.campus_code)
    if not parsed_slots:
        raise HTTPException(status_code=400, detail="未识别到有效课程行，请参考格式：周一 08:00-09:45 高等数学 教综S-402")

    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (req.user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        conn.execute("DELETE FROM schedule_slots WHERE user_id = ?", (req.user_id,))
        for s in parsed_slots:
            conn.execute(
                """
                INSERT INTO schedule_slots (user_id, weekday, active_weeks, course_name, start_time, end_time, building_node_id, floor, course_intensity)
                VALUES (?, ?, '1-16', ?, ?, ?, ?, ?, ?)
                """,
                (
                    req.user_id,
                    s["weekday"],
                    s["course_name"],
                    s["start_time"],
                    s["end_time"],
                    s["building_node_id"],
                    s["floor"],
                    s["course_intensity"],
                ),
            )
        saved_rows = conn.execute(
            "SELECT * FROM schedule_slots WHERE user_id = ? ORDER BY weekday, start_time",
            (req.user_id,),
        ).fetchall()
        saved_slots = [dict(r) for r in saved_rows]
        graph = campus_registry.get(req.campus_code)
        gaps = extract_daily_gaps(saved_slots, graph, user["default_dorm_node"])
        conflicts = detect_schedule_conflicts(saved_slots, graph)
        return {"imported_count": len(saved_slots), "daily_gaps": gaps, "conflicts": conflicts}


@app.post("/api/v1/schedule/resolve-conflict")
def resolve_schedule_conflict(req: ResolveConflictRequest):
    """消解补修/免听课程冲突：保留用户实际去上的那门课，移除冲突的免听/不去课程"""
    with db_session() as conn:
        for sid in req.drop_slot_ids:
            if sid != req.keep_slot_id:
                conn.execute(
                    "DELETE FROM schedule_slots WHERE id = ? AND user_id = ?",
                    (sid, req.user_id),
                )
    return {"status": "resolved", "kept_slot_id": req.keep_slot_id, "dropped_count": len(req.drop_slot_ids)}


@app.post("/api/v1/schedule/import")
def import_schedule(req: ScheduleImportRequest):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (req.user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")

        conn.execute("DELETE FROM schedule_slots WHERE user_id = ?", (req.user_id,))
        slots_to_insert = (
            _default_schedule_for_campus(req.campus_code)
            if req.use_demo_preset or not req.slots
            else [s.model_dump() for s in req.slots]
        )
        for s in slots_to_insert:
            conn.execute(
                """
                INSERT INTO schedule_slots (user_id, weekday, active_weeks, course_name, start_time, end_time, building_node_id, floor, course_intensity)
                VALUES (?, ?, '1-16', ?, ?, ?, ?, ?, ?)
                """,
                (
                    req.user_id,
                    s["weekday"],
                    s["course_name"],
                    s["start_time"],
                    s["end_time"],
                    s["building_node_id"],
                    s.get("floor", 1),
                    s.get("course_intensity", "NORMAL"),
                ),
            )

        graph = campus_registry.get(req.campus_code)
        gaps = extract_daily_gaps(slots_to_insert, graph, user["default_dorm_node"])
        return {"imported_count": len(slots_to_insert), "daily_gaps": gaps}


@app.get("/api/v1/schedule/gaps")
def get_schedule_gaps(user_id: str, weekday: Optional[int] = Query(default=None, ge=1, le=7)):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        if weekday is not None:
            rows = conn.execute(
                "SELECT * FROM schedule_slots WHERE user_id = ? AND weekday = ? ORDER BY start_time",
                (user_id, weekday),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM schedule_slots WHERE user_id = ? ORDER BY weekday, start_time",
                (user_id,),
            ).fetchall()
        slots = [dict(r) for r in rows]
        graph = campus_registry.get(user["campus_code"])
        gaps = extract_daily_gaps(slots, graph, user["default_dorm_node"])
        conflicts = detect_schedule_conflicts(slots, graph)
        live_status = detect_live_gap_status(slots, graph, user["default_dorm_node"])
        return {
            "campus_code": user["campus_code"],
            "slots": slots,
            "gaps": gaps,
            "conflicts": conflicts,
            "live_status": live_status,
        }


@app.get("/api/v1/calendar/{calendar_token}.ics", response_class=PlainTextResponse)
def get_ics_subscription(calendar_token: str):
    with db_session() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE calendar_token = ?", (calendar_token,)
        ).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="无效的日历订阅链接")
        rows = conn.execute(
            "SELECT * FROM schedule_slots WHERE user_id = ? ORDER BY start_time",
            (user["id"],),
        ).fetchall()
        graph = campus_registry.get(user["campus_code"])
        gaps = extract_daily_gaps([dict(r) for r in rows], graph, user["default_dorm_node"])
        ics_body = build_ics_calendar(user["nickname"], graph.campus_name, gaps)
        return PlainTextResponse(content=ics_body, media_type="text/calendar; charset=utf-8")


@app.post("/api/v1/recommend/cards", response_model=RecommendResponse)
def recommend_cards(req: RecommendRequest):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (req.user_id,)).fetchone()
        ab_group = req.override_ab_group or (user["ab_group"] if user else "TREATMENT")
        cat_weights = json.loads(user["category_weights"]) if (user and user["category_weights"]) else {}
        speed = req.walk_speed_factor or (float(user["walk_speed_factor"] or 1.0) if user else 1.0)

        task_rows = conn.execute(
            "SELECT * FROM user_tasks WHERE user_id = ? AND status IN ('ACTIVE', 'SUSPENDED')",
            (req.user_id,),
        ).fetchall()
        tasks = [dict(r) for r in task_rows]

        # 若当前模式（如放松回血或深夜办事）在用户个人池里不足 3 条，自动从 52 条预存库中临时补充同模式候选，防止拿刷题凑数
        target_cat_map = {"STUDY": ("STUDY",), "ERRAND": ("ERRAND", "LIFE"), "RECOVERY": ("RECOVERY",)}
        wanted_cats = target_cat_map.get(req.energy_mode, ("ERRAND",))
        existing_tpl_ids = {t.get("template_id") for t in tasks if t.get("template_id")}
        same_mode_count = sum(1 for t in tasks if t.get("category") in wanted_cats)
        if same_mode_count < 3:
            tpl_rows = conn.execute(
                f"SELECT * FROM task_templates WHERE category IN ({','.join('?' for _ in wanted_cats)}) LIMIT 6",
                wanted_cats,
            ).fetchall()
            for r in tpl_rows:
                if r["template_id"] not in existing_tpl_ids:
                    tasks.append(
                        {
                            "task_id": f"tpl_{r['template_id']}",
                            "template_id": r["template_id"],
                            "title": r["title"],
                            "category": r["category"],
                            "poi_category": r["poi_category"],
                            "target_poi_id": None,
                            "est_duration_min": r["default_duration_min"],
                            "remaining_min": r["default_duration_min"],
                            "min_slice_min": r["min_slice_min"],
                            "is_interruptible": r["is_interruptible"],
                            "is_splittable": r["is_splittable"],
                            "cognitive_load": r["cognitive_load"],
                            "is_recurring": r["is_recurring"],
                            "status": "ACTIVE",
                        }
                    )

        graph = campus_registry.get(req.campus_code)

        return compute_recommendations(
            req=req,
            graph=graph,
            tasks=tasks,
            conn=conn,
            ab_group=ab_group,
            user_category_weights=cat_weights,
            walk_speed_factor=speed,
        )


@app.get("/api/v1/tasks/templates")
def list_task_templates(category: Optional[str] = None):
    with db_session() as conn:
        if category:
            rows = conn.execute(
                "SELECT * FROM task_templates WHERE category = ? ORDER BY template_id",
                (category.upper(),),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM task_templates ORDER BY template_id").fetchall()
        return {"count": len(rows), "templates": [dict(r) for r in rows]}


@app.get("/api/v1/tasks/my")
def list_my_tasks(user_id: str):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM user_tasks WHERE user_id = ? ORDER BY CASE status WHEN 'ACTIVE' THEN 0 WHEN 'SUSPENDED' THEN 1 ELSE 2 END, created_at DESC",
            (user_id,),
        ).fetchall()
        return {"tasks": [dict(r) for r in rows]}


@app.post("/api/v1/tasks/activate")
def activate_template_task(req: ActivateTemplateRequest):
    with db_session() as conn:
        tpl = conn.execute(
            "SELECT * FROM task_templates WHERE template_id = ?", (req.template_id,)
        ).fetchone()
        if not tpl:
            raise HTTPException(status_code=404, detail="任务模板不存在")
        existing = conn.execute(
            "SELECT task_id FROM user_tasks WHERE user_id = ? AND template_id = ? AND status IN ('ACTIVE', 'SUSPENDED')",
            (req.user_id, req.template_id),
        ).fetchone()
        if existing:
            return {"status": "already_active", "task_id": existing["task_id"]}

        task_id = f"ut_{uuid.uuid4().hex[:10]}"
        conn.execute(
            """
            INSERT INTO user_tasks (
                task_id, user_id, template_id, title, category,
                poi_category, target_poi_id, est_duration_min, remaining_min,
                min_slice_min, is_interruptible, is_splittable,
                cognitive_load, is_recurring, deadline, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, NULL, 'ACTIVE', ?)
            """,
            (
                task_id,
                req.user_id,
                tpl["template_id"],
                tpl["title"],
                tpl["category"],
                tpl["poi_category"],
                tpl["default_duration_min"],
                tpl["default_duration_min"],
                tpl["min_slice_min"],
                tpl["is_interruptible"],
                tpl["is_splittable"],
                tpl["cognitive_load"],
                tpl["is_recurring"],
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        return {"status": "activated", "task_id": task_id}


async def _enrich_task_with_llm(task_id: str, raw_text: str) -> None:
    parsed = await parse_task_async(raw_text)
    with db_session() as conn:
        conn.execute(
            """
            UPDATE user_tasks
            SET title = ?, category = ?, poi_category = ?,
                est_duration_min = ?, remaining_min = ?, min_slice_min = ?,
                is_splittable = ?, is_interruptible = ?, cognitive_load = ?, deadline = ?
            WHERE task_id = ?
            """,
            (
                parsed["clean_title"],
                parsed["category"],
                parsed["poi_category"],
                parsed["est_duration_min"],
                parsed["est_duration_min"],
                parsed["min_slice_min"],
                1 if parsed["is_splittable"] else 0,
                1 if parsed["is_interruptible"] else 0,
                parsed["cognitive_load"],
                parsed["deadline"],
                task_id,
            ),
        )


@app.post("/api/v1/tasks/custom")
async def create_custom_task(req: CustomTaskRequest, background_tasks: BackgroundTasks):
    """创建自定义任务卡片：支持用户显式绑定到达地点、类别与时长；未指定时自动拆解"""
    initial = parse_task_with_rules(req.raw_text)
    final_category = req.category or initial["category"]
    final_duration = req.est_duration_min or initial["est_duration_min"]
    final_poi_id = req.target_poi_id or None
    final_poi_cat = None if final_poi_id else initial["poi_category"]

    task_id = f"ut_{uuid.uuid4().hex[:10]}"
    now_iso = datetime.now().isoformat(timespec="seconds")

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO user_tasks (
                task_id, user_id, template_id, title, category,
                poi_category, target_poi_id, est_duration_min, remaining_min,
                min_slice_min, is_interruptible, is_splittable,
                cognitive_load, is_recurring, pickup_code, deadline, status, created_at
            ) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'ACTIVE', ?)
            """,
            (
                task_id,
                req.user_id,
                initial["clean_title"],
                final_category,
                final_poi_cat,
                final_poi_id,
                final_duration,
                final_duration,
                min(final_duration, initial["min_slice_min"]),
                1 if initial["is_interruptible"] else 0,
                1 if initial["is_splittable"] else 0,
                initial["cognitive_load"],
                initial.get("pickup_code"),
                initial["deadline"],
                now_iso,
            ),
        )

    # 仅在用户未显式指定地点/分类/时长时，才让后台 LLM 异步精修
    if not (req.target_poi_id or req.category or req.est_duration_min):
        background_tasks.add_task(_enrich_task_with_llm, task_id, req.raw_text)

    initial["category"] = final_category
    initial["est_duration_min"] = final_duration
    initial["target_poi_id"] = final_poi_id
    return {"task_id": task_id, "parsed": initial}


@app.post("/api/v1/tasks/dismiss")
def dismiss_task_card(req: DismissTaskRequest):
    """卡片“换一个”隐式负反馈：轻量下调该类别权重，越用越懂用户"""
    with db_session() as conn:
        cat = req.category
        if not cat:
            row = conn.execute("SELECT category FROM user_tasks WHERE task_id = ?", (req.task_id,)).fetchone()
            cat = row["category"] if row else None
        if cat:
            _bump_user_category_weight(conn, req.user_id, cat, delta=-0.03)
    return {"status": "dismissed", "task_id": req.task_id}


@app.delete("/api/v1/tasks/{task_id}")
def delete_user_task(task_id: str, user_id: str):
    with db_session() as conn:
        conn.execute("DELETE FROM user_tasks WHERE task_id = ? AND user_id = ?", (task_id, user_id))
    return {"deleted": True, "task_id": task_id}


@app.post("/api/v1/execution/start")
def start_execution(req: ExecutionStartRequest):
    graph = campus_registry.get(req.campus_code)
    now_dt = datetime.now()
    hhmm = req.current_time or now_dt.strftime("%H:%M")
    next_class_min = hhmm_to_minutes(hhmm) + req.gap_minutes
    leg_to_end = graph.leg_to_end_min(req.poi_id, req.end_node_id, 1, req.end_node_id, req.end_floor, hhmm)
    must_leave_in = max(1.0, round(req.gap_minutes - leg_to_end - 2.0, 1))
    must_leave_at = minutes_to_hhmm(int(round(next_class_min - leg_to_end - 2.0)))

    return {
        "session_id": f"exec_{uuid.uuid4().hex[:8]}",
        "must_leave_in_min": must_leave_in,
        "must_leave_at": must_leave_at,
        "leg_to_end_min": leg_to_end,
    }


@app.post("/api/v1/execution/finish")
def finish_execution(req: ExecutionFinishRequest):
    with db_session() as conn:
        for tid in req.task_ids:
            row = conn.execute(
                "SELECT * FROM user_tasks WHERE task_id = ? AND user_id = ?", (tid, req.user_id)
            ).fetchone()
            if not row:
                continue
            if req.outcome == "COMPLETED":
                if row["is_recurring"]:
                    # 循环任务当日进入冷却期（次日 00:00 自动恢复），避免同一天反复刷屏审美疲劳
                    tomorrow_start = (datetime.now() + timedelta(days=1)).replace(
                        hour=0, minute=0, second=0, microsecond=0
                    ).isoformat(timespec="seconds")
                    conn.execute(
                        "UPDATE user_tasks SET remaining_min = est_duration_min, status = 'ACTIVE', cooldown_until = ? WHERE task_id = ?",
                        (tomorrow_start, tid),
                    )
                else:
                    conn.execute("UPDATE user_tasks SET status = 'DONE' WHERE task_id = ?", (tid,))
                # 二阶段轻量在线个性化偏好更新
                _bump_user_category_weight(conn, req.user_id, row["category"], delta=0.04)
            elif req.outcome == "SUSPENDED_CROWDED":
                conn.execute("UPDATE user_tasks SET status = 'SUSPENDED' WHERE task_id = ?", (tid,))
            elif req.outcome == "PAUSED" and req.worked_minutes:
                new_rem = max(3, int(row["remaining_min"]) - int(req.worked_minutes))
                conn.execute("UPDATE user_tasks SET remaining_min = ? WHERE task_id = ?", (new_rem, tid))

        # 众包反馈回流校园时效地图（隐私脱敏）
        effective_wait = req.wait_level or ("CROWDED" if req.outcome == "SUSPENDED_CROWDED" else None)
        crowd_recorded = None
        if req.poi_id and effective_wait:
            crowd_recorded = record_crowd_feedback(conn, req.campus_code, req.poi_id, effective_wait)

    return {"status": "ok", "outcome": req.outcome, "crowd_recorded": crowd_recorded}


def _bump_user_category_weight(conn, user_id: str, category: str, delta: float) -> None:
    row = conn.execute("SELECT category_weights FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        return
    weights = json.loads(row["category_weights"] or "{}")
    cur = float(weights.get(category, 0.5))
    weights[category] = round(min(0.95, max(0.15, cur + delta)), 3)
    conn.execute("UPDATE users SET category_weights = ? WHERE id = ?", (json.dumps(weights), user_id))


@app.get("/api/v1/timemap/status")
def get_timemap_status(campus_code: str = "SHAHE", current_time: Optional[str] = None):
    graph = campus_registry.get(campus_code.upper())
    hhmm = current_time or datetime.now().strftime("%H:%M")
    items = []
    with db_session() as conn:
        for poi in graph.list_timemap_pois():
            est = estimate_poi_wait(conn, graph, poi["id"], hhmm)
            items.append(
                {
                    "poi_id": poi["id"],
                    "name": poi["name"],
                    "short_name": poi["short_name"],
                    "categories": poi.get("categories", []),
                    "is_open": graph.is_poi_open(poi["id"], hhmm),
                    "open_hours": poi.get("open_hours", []),
                    "wait_min": est["wait_min"],
                    "crowd_level": est["crowd_level"],
                    "badge_text": est["badge_text"],
                    "last_report_ago_min": est["last_report_ago_min"],
                }
            )
    return {"campus_code": graph.campus_code, "campus_name": graph.campus_name, "time": hhmm, "pois": items}


@app.post("/api/v1/timemap/report")
def report_timemap(req: CrowdReportRequest):
    with db_session() as conn:
        rec = record_crowd_feedback(conn, req.campus_code, req.poi_id, req.wait_level, req.current_time)
    return {"status": "recorded", "data": rec}


@app.post("/api/v1/telemetry/batch")
def collect_telemetry(req: TelemetryBatchRequest):
    now_iso = datetime.now().isoformat(timespec="seconds")
    with db_session() as conn:
        for ev in req.events:
            conn.execute(
                """
                INSERT INTO event_logs (user_id, ab_group, session_id, event_type, payload, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (req.user_id, req.ab_group, ev.session_id, ev.event_type, json.dumps(ev.payload, ensure_ascii=False), now_iso),
            )
    return {"accepted": len(req.events)}


@app.get("/api/v1/telemetry/summary")
def get_telemetry_summary():
    """结项答辩实时统计看板：对比实验组与对照组的核心漏斗指标"""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT ab_group, event_type, COUNT(1) AS cnt
            FROM event_logs
            GROUP BY ab_group, event_type
            """
        ).fetchall()
    summary: dict[str, dict[str, int]] = {"TREATMENT": {}, "CONTROL": {}}
    for r in rows:
        summary.setdefault(r["ab_group"], {})[r["event_type"]] = int(r["cnt"])
    return {"summary": summary}
