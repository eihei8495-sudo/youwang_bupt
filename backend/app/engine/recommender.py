"""“时间—空间—任务”三元匹配推荐引擎（支持 A/B 对照分流、双任务打包与防迟到红线计算）"""

from __future__ import annotations

import math
import sqlite3
import time
from datetime import datetime
from typing import Optional

from ..schemas import RecommendCard, RecommendRequest, RecommendResponse, TimeBreakdown
from .campus_graph import CampusGraph, hhmm_to_minutes, minutes_to_hhmm
from .timemap import estimate_poi_wait

# 脑力电量状态 x 任务类别/脑力等级匹配矩阵
ENERGY_MATCH_MATRIX: dict[str, dict[str, float]] = {
    "STUDY": {
        "STUDY_HIGH": 1.00,
        "STUDY_MEDIUM": 0.92,
        "STUDY_LOW": 0.78,
        "ERRAND_LOW": 0.50,
        "ERRAND_MEDIUM": 0.55,
        "LIFE_LOW": 0.42,
        "RECOVERY_LOW": 0.30,
    },
    "ERRAND": {
        "ERRAND_LOW": 1.00,
        "ERRAND_MEDIUM": 0.90,
        "LIFE_LOW": 0.85,
        "STUDY_LOW": 0.65,
        "STUDY_MEDIUM": 0.58,
        "STUDY_HIGH": 0.40,
        "RECOVERY_LOW": 0.48,
    },
    "RECOVERY": {
        "RECOVERY_LOW": 1.00,
        "LIFE_LOW": 0.80,
        "ERRAND_LOW": 0.60,
        "STUDY_LOW": 0.38,
        "STUDY_MEDIUM": 0.22,
        "STUDY_HIGH": 0.10,
    },
}


def _energy_score(category: str, cognitive_load: str, energy_mode: str) -> float:
    table = ENERGY_MATCH_MATRIX.get(energy_mode, ENERGY_MATCH_MATRIX["ERRAND"])
    return table.get(f"{category}_{cognitive_load}", 0.5)


def _urgency_score(deadline_iso: Optional[str], is_recurring: bool, now_dt: datetime) -> float:
    if not deadline_iso:
        return 0.45 if is_recurring else 0.55
    try:
        ddl = datetime.fromisoformat(deadline_iso)
    except ValueError:
        return 0.50
    hours_left = max(0.0, (ddl - now_dt).total_seconds() / 3600.0)
    return round(1.0 / (1.0 + hours_left / 24.0), 4)


def _detour_badge(detour_min: float, poi_id: Optional[str], same_building: bool) -> str:
    if not poi_id:
        return "原地可做 · 零绕路"
    if same_building:
        return "同楼顺路 · 不出教学楼"
    if detour_min <= 2.0:
        return f"极度顺路 · 仅多走 {detour_min:.1f} 分钟"
    if detour_min <= 4.5:
        return f"顺路可达 · 多走 {detour_min:.1f} 分钟"
    return f"微绕路 · 多走 {detour_min:.1f} 分钟"


def compute_recommendations(
    req: RecommendRequest,
    graph: CampusGraph,
    tasks: list[dict],
    conn: Optional[sqlite3.Connection] = None,
    ab_group: str = "TREATMENT",
    user_category_weights: Optional[dict[str, float]] = None,
    walk_speed_factor: float = 1.0,
    now_dt: Optional[datetime] = None,
) -> RecommendResponse:
    t0 = time.perf_counter()
    now_dt = now_dt or datetime.now()
    hhmm = req.current_time or now_dt.strftime("%H:%M")
    now_min_of_day = hhmm_to_minutes(hhmm)
    next_class_min = now_min_of_day + req.gap_minutes
    speed = float(req.walk_speed_factor or walk_speed_factor or 1.0)
    excluded_set = set(req.exclude_task_ids or [])

    start_name = graph.get_node_name(req.start_node_id)
    end_name = graph.get_node_name(req.end_node_id)
    context_summary = f"{start_name}({req.start_floor}F) → {end_name}({req.end_floor}F) · 空档 {req.gap_minutes} 分钟"

    direct_min = graph.direct_travel_min(
        req.start_node_id, req.start_floor, req.end_node_id, req.end_floor, hhmm, speed
    )
    start_b = graph.get_node(req.start_node_id)
    start_parent = start_b["parent_building"] if start_b else req.start_node_id

    # 对照组 (CONTROL)：传统待办工具基线（仅按截止时间/创建时间展示，不做时空过滤与顺路排序）
    if ab_group == "CONTROL":
        control_cards = _build_control_cards(req, graph, tasks, hhmm, next_class_min, direct_min)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return RecommendResponse(
            ab_group="CONTROL",
            campus_code=req.campus_code,
            context_summary=context_summary,
            cards=control_cards,
            filtered_out_count=0,
            compute_ms=elapsed_ms,
        )

    # 实验组 (TREATMENT)：完整三元匹配引擎
    candidates: list[dict] = []
    filtered_out = 0
    pref_map = user_category_weights or {}
    has_personal_pref = bool(pref_map)

    for task in tasks:
        if task.get("status", "ACTIVE") not in ("ACTIVE", "SUSPENDED"):
            continue
        if task.get("task_id") in excluded_set:
            continue
        # 脑力模式硬语义护栏：放松回血绝不推刷题学习；满电学习绝不推纯休息
        t_cat = task.get("category", "ERRAND")
        if req.energy_mode == "RECOVERY" and t_cat == "STUDY":
            continue
        if req.energy_mode == "STUDY" and t_cat == "RECOVERY":
            continue
        if req.energy_mode == "ERRAND" and t_cat == "STUDY" and task.get("cognitive_load") == "HIGH":
            continue
        cd_until = task.get("cooldown_until")
        if cd_until:
            try:
                if datetime.fromisoformat(cd_until) > now_dt:
                    continue
            except ValueError:
                pass

        poi_cat = task.get("poi_category")
        target_poi = task.get("target_poi_id")
        if target_poi and graph.get_node(target_poi):
            candidate_pois: list[Optional[str]] = [target_poi]
        elif poi_cat:
            pois = graph.list_pois_by_category(poi_cat)
            candidate_pois = [p["id"] for p in pois] if pois else [None]
        else:
            candidate_pois = [None]

        best_for_task: Optional[dict] = None

        for poi_id in candidate_pois:
            if poi_id and not graph.is_poi_open(poi_id, hhmm):
                continue

            total_travel = graph.via_poi_travel_min(
                req.start_node_id, req.start_floor, poi_id, req.end_node_id, req.end_floor, hhmm, speed
            )
            detour_min = round(max(0.0, total_travel - direct_min), 2)

            wait_info = estimate_poi_wait(conn, graph, poi_id, hhmm, now_dt=now_dt)
            wait_min = float(wait_info["wait_min"])

            poi_node = graph.get_node(poi_id) if poi_id else None
            same_building = bool(poi_node and poi_node.get("parent_building") == start_parent)
            buffer_min = 1.5 if (not poi_id or same_building) else 2.5
            switch_min = 1.0

            avail_work = req.gap_minutes - total_travel - wait_min - buffer_min - switch_min
            est_dur = float(task.get("remaining_min") or task.get("est_duration_min", 8))
            min_slice = float(task.get("min_slice_min", est_dur))
            is_splittable = bool(task.get("is_splittable", False))

            if is_splittable:
                if avail_work < min_slice:
                    continue
                assigned_work = round(min(est_dur, avail_work), 1)
            else:
                if avail_work < est_dur:
                    continue
                assigned_work = round(est_dur, 1)

            # 闭馆终点校验：确保赶到并办完任务时 POI 尚未午休/关门
            if poi_id:
                leg1_min = graph.direct_travel_min(
                    req.start_node_id, req.start_floor, poi_id, int(poi_node.get("floor", 1)) if poi_node else 1, hhmm, speed
                )
                if not graph.is_poi_open(poi_id, hhmm, needed_min=leg1_min + wait_min + assigned_work):
                    continue

            # 四维归一化打分
            delta_t = detour_min + wait_min
            s_detour = math.exp(-0.22 * max(0.0, delta_t))

            net_free = max(1.0, req.gap_minutes - direct_min)
            rho = (assigned_work + delta_t) / net_free
            s_fit = max(0.0, 1.0 - min(1.0, abs(rho - 0.72) / 0.72))

            s_urgency = _urgency_score(task.get("deadline"), bool(task.get("is_recurring", False)), now_dt)
            s_energy = _energy_score(task.get("category", "ERRAND"), task.get("cognitive_load", "LOW"), req.energy_mode)
            s_pref = float(pref_map.get(task.get("category", "ERRAND"), 0.5))

            if has_personal_pref:
                score = 0.25 * s_detour + 0.15 * s_urgency + 0.15 * s_fit + 0.35 * s_energy + 0.10 * s_pref
            else:
                score = 0.30 * s_detour + 0.18 * s_urgency + 0.12 * s_fit + 0.40 * s_energy

            # 同楼顺路微加成（特别保护北邮高楼层课间体验）
            if poi_id and same_building:
                score += 0.05

            leg_to_end = graph.leg_to_end_min(
                poi_id, req.start_node_id, req.start_floor, req.end_node_id, req.end_floor, hhmm, speed
            )
            must_leave_in = max(1.0, round(req.gap_minutes - leg_to_end - 2.0, 1))
            must_leave_at = minutes_to_hhmm(int(round(next_class_min - leg_to_end - 2.0)))
            arrive_early = max(1.0, round(req.gap_minutes - total_travel - wait_min - assigned_work, 1))

            cand = {
                "task": task,
                "poi_id": poi_id,
                "poi_name": poi_node["short_name"] if poi_node else "当前座位/线上",
                "same_building": same_building,
                "score": round(score, 4),
                "detour_min": detour_min,
                "total_travel": total_travel,
                "wait_min": wait_min,
                "wait_info": wait_info,
                "assigned_work": assigned_work,
                "buffer_min": buffer_min,
                "arrive_early": arrive_early,
                "must_leave_in": must_leave_in,
                "must_leave_at": must_leave_at,
                "rho": rho,
                "s_detour": s_detour,
                "s_urgency": s_urgency,
            }
            if best_for_task is None or cand["score"] > best_for_task["score"]:
                best_for_task = cand

        if best_for_task is not None:
            candidates.append(best_for_task)
        else:
            filtered_out += 1

    candidates.sort(key=lambda c: c["score"], reverse=True)

    # 长空档 (>=30min) 尝试生成 1 张顺路双任务组合卡
    bundle_card = _try_build_bundle_card(req, graph, candidates, hhmm, next_class_min, direct_min)

    # Top-3 异质多样性重排（避免同时推 3 个同类任务）
    selected_cards: list[RecommendCard] = []
    used_categories: set[str] = set()
    used_task_ids: set[str] = set()

    if bundle_card is not None:
        selected_cards.append(bundle_card)
        used_task_ids.update(bundle_card.task_ids)

    # 先挑符合当前主模式的高分任务，保证三个状态切换时卡片显著不同
    primary_cats = {
        "STUDY": {"STUDY"},
        "ERRAND": {"ERRAND", "LIFE"},
        "RECOVERY": {"RECOVERY"},
    }.get(req.energy_mode, {"ERRAND"})

    for cand in candidates:
        if len(selected_cards) >= 3:
            break
        tid = cand["task"]["task_id"]
        cat = cand["task"]["category"]
        if tid in used_task_ids:
            continue
        if cat in primary_cats:
            selected_cards.append(_candidate_to_card(cand, direct_min, len(selected_cards) + 1))
            used_categories.add(cat)
            used_task_ids.add(tid)

    # 若主模式不足 3 张，再按高分补齐非冲突类别
    for cand in candidates:
        if len(selected_cards) >= 3:
            break
        tid = cand["task"]["task_id"]
        if tid in used_task_ids:
            continue
        selected_cards.append(_candidate_to_card(cand, direct_min, len(selected_cards) + 1))
        used_task_ids.add(tid)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return RecommendResponse(
        ab_group="TREATMENT",
        campus_code=req.campus_code,
        context_summary=context_summary,
        cards=selected_cards,
        filtered_out_count=filtered_out,
        compute_ms=elapsed_ms,
    )


def _candidate_to_card(cand: dict, direct_min: float, rank: int) -> RecommendCard:
    task = cand["task"]
    wait_info = cand["wait_info"]
    total_cost = round(cand["total_travel"] + cand["wait_min"] + cand["assigned_work"], 1)

    reasons = []
    if not cand["poi_id"]:
        reasons.append("零移动开销")
    elif cand["same_building"]:
        reasons.append("同楼不出门")
    elif cand["detour_min"] <= 2.5:
        reasons.append("高度顺路")
    if cand["s_urgency"] >= 0.7:
        reasons.append("截止临近")
    if task.get("is_splittable"):
        reasons.append("可随时中断")
    if cand["arrive_early"] >= 4.0:
        reasons.append(f"提前{cand['arrive_early']:.0f}分钟到下节课")

    return RecommendCard(
        card_id=f"card_{rank}_{task['task_id']}",
        is_bundle=False,
        task_ids=[task["task_id"]],
        title=task["title"],
        category=task["category"],
        poi_id=cand["poi_id"],
        poi_name=cand["poi_name"],
        pickup_code=task.get("pickup_code"),
        cognitive_load=task.get("cognitive_load", "LOW"),
        score=cand["score"],
        detour_badge=_detour_badge(cand["detour_min"], cand["poi_id"], cand["same_building"]),
        time_summary=f"总耗时约 {total_cost:.0f} 分钟（交通{cand['total_travel']:.1f}m + 排队{cand['wait_min']:.1f}m + 办事{cand['assigned_work']:.0f}m）",
        crowd_badge=wait_info["badge_text"],
        crowd_level=wait_info["crowd_level"],
        reason_tags=reasons[:3],
        breakdown=TimeBreakdown(
            direct_travel_min=direct_min,
            total_travel_min=cand["total_travel"],
            detour_min=cand["detour_min"],
            wait_min=cand["wait_min"],
            task_work_min=cand["assigned_work"],
            buffer_min=cand["buffer_min"],
            arrive_early_min=cand["arrive_early"],
            must_leave_in_min=cand["must_leave_in"],
            must_leave_at=cand["must_leave_at"],
        ),
    )


def _try_build_bundle_card(
    req: RecommendRequest,
    graph: CampusGraph,
    candidates: list[dict],
    hhmm: str,
    next_class_min: int,
    direct_min: float,
) -> Optional[RecommendCard]:
    """当空档 >= 30 分钟时，尝试把两个距离很近的顺路跑腿/生活任务打包为一条高效动线"""
    if req.gap_minutes < 30 or len(candidates) < 2:
        return None
    poi_cands = [c for c in candidates[:6] if c["poi_id"] is not None]
    if len(poi_cands) < 2:
        return None

    for i in range(len(poi_cands)):
        for j in range(i + 1, len(poi_cands)):
            c1, c2 = poi_cands[i], poi_cands[j]
            p1, p2 = c1["poi_id"], c2["poi_id"]
            if p1 == p2:
                continue
            hop = graph.plane_walk_min(p1, p2)
            if hop > 3.0:
                continue
            leg_start_p1 = graph.direct_travel_min(req.start_node_id, req.start_floor, p1, 1, hhmm)
            leg_p2_end = graph.direct_travel_min(p2, 1, req.end_node_id, req.end_floor, hhmm)
            total_travel = round(leg_start_p1 + hop + leg_p2_end, 1)
            total_wait = round(c1["wait_min"] + c2["wait_min"], 1)
            total_work = round(c1["assigned_work"] + c2["assigned_work"], 1)
            buffer_min = 3.0

            if total_travel + total_wait + total_work + buffer_min + 1.0 > req.gap_minutes:
                continue

            detour_min = round(max(0.0, total_travel - direct_min), 1)
            arrive_early = max(1.0, round(req.gap_minutes - total_travel - total_wait - total_work, 1))
            must_leave_in = max(1.0, round(req.gap_minutes - leg_p2_end - 2.0, 1))
            must_leave_at = minutes_to_hhmm(int(round(next_class_min - leg_p2_end - 2.0)))

            return RecommendCard(
                card_id=f"bundle_{c1['task']['task_id']}_{c2['task']['task_id']}",
                is_bundle=True,
                task_ids=[c1["task"]["task_id"], c2["task"]["task_id"]],
                title=f"顺路组合：{c1['task']['title']} + {c2['task']['title']}",
                category="ERRAND",
                poi_id=p1,
                poi_name=f"{c1['poi_name']} → {c2['poi_name']}",
                cognitive_load="LOW",
                score=round(min(0.99, (c1["score"] + c2["score"]) / 2.0 + 0.08), 4),
                detour_badge=f"一趟双办 · 两点仅距 {hop:.1f} 分钟",
                time_summary=f"串联总耗时约 {total_travel + total_wait + total_work:.0f} 分钟（提前 {arrive_early:.0f}m 到教室）",
                crowd_badge=c1["wait_info"]["badge_text"],
                crowd_level=c1["wait_info"]["crowd_level"],
                reason_tags=["长空档组合", "顺路省时", "防迟到护航"],
                breakdown=TimeBreakdown(
                    direct_travel_min=direct_min,
                    total_travel_min=total_travel,
                    detour_min=detour_min,
                    wait_min=total_wait,
                    task_work_min=total_work,
                    buffer_min=buffer_min,
                    arrive_early_min=arrive_early,
                    must_leave_in_min=must_leave_in,
                    must_leave_at=must_leave_at,
                ),
            )
    return None


def _build_control_cards(
    req: RecommendRequest,
    graph: CampusGraph,
    tasks: list[dict],
    hhmm: str,
    next_class_min: int,
    direct_min: float,
) -> list[RecommendCard]:
    """对照组：按传统待办清单顺序展示前 6 项（不考虑空间顺路与排队耗时）"""
    active = [t for t in tasks if t.get("status", "ACTIVE") in ("ACTIVE", "SUSPENDED")]
    active.sort(key=lambda t: (t.get("deadline") or "9999-12-31", t.get("created_at") or ""))
    cards: list[RecommendCard] = []
    must_leave_at = minutes_to_hhmm(int(round(next_class_min - direct_min - 2.0)))
    for idx, t in enumerate(active[:6]):
        est = float(t.get("est_duration_min", 10))
        cards.append(
            RecommendCard(
                card_id=f"ctrl_{idx+1}_{t['task_id']}",
                is_bundle=False,
                task_ids=[t["task_id"]],
                title=t["title"],
                category=t.get("category", "ERRAND"),
                poi_id=t.get("target_poi_id"),
                poi_name="普通待办清单（对照组）",
                pickup_code=t.get("pickup_code"),
                cognitive_load=t.get("cognitive_load", "LOW"),
                score=0.5,
                detour_badge="对照组模式 · 未启用时空顺路排序",
                time_summary=f"预估任务耗时 {est:.0f} 分钟",
                crowd_badge="对照组模式 · 未接入校园时效地图",
                crowd_level="FREE",
                reason_tags=["对照组展示"],
                breakdown=TimeBreakdown(
                    direct_travel_min=direct_min,
                    total_travel_min=direct_min,
                    detour_min=0.0,
                    wait_min=0.0,
                    task_work_min=est,
                    buffer_min=2.0,
                    arrive_early_min=max(0.0, round(req.gap_minutes - direct_min - est, 1)),
                    must_leave_in_min=max(1.0, round(req.gap_minutes - direct_min - 2.0, 1)),
                    must_leave_at=must_leave_at,
                ),
            )
        )
    return cards
