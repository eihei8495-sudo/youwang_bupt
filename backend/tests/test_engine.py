"""《邮往直前》核心算法与 FastAPI 接口自动化测试套件"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

# 确保可从任意目录直接运行 pytest
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.database import db_session, init_db
from app.engine.campus_graph import campus_registry
from app.engine.recommender import compute_recommendations
from app.engine.timemap import estimate_poi_wait, record_crowd_feedback
from app.main import app
from app.schemas import RecommendRequest


def test_benbu_jiao3_elevator_penalty():
    """验证北邮本部教三楼高峰期高楼层垂直耗时惩罚大于平峰期"""
    graph = campus_registry.get("BENBU")
    peak_t = graph.direct_travel_min("BENBU_JIAO3", 7, "BENBU_JIAO4", 2, "09:50")
    offpeak_t = graph.direct_travel_min("BENBU_JIAO3", 7, "BENBU_JIAO4", 2, "14:20")
    assert peak_t > offpeak_t
    assert peak_t >= 5.0


def test_ema_timemap_decay_behavior():
    """验证众包实时拥堵反馈在 5 分钟内显著拉高预计排队时间，90 分钟后回落至先验基线"""
    init_db()
    graph = campus_registry.get("SHAHE")
    now = datetime(2026, 11, 10, 10, 0, 0)

    with db_session() as conn:
        conn.execute("DELETE FROM crowd_feedbacks WHERE poi_id = 'SHAHE_PRINT_JZS_1F'")
        base = estimate_poi_wait(conn, graph, "SHAHE_PRINT_JZS_1F", "10:00", now_dt=now)
        record_crowd_feedback(conn, "SHAHE", "SHAHE_PRINT_JZS_1F", "CROWDED", "10:00", now_dt=now)
        after_5m = estimate_poi_wait(
            conn, graph, "SHAHE_PRINT_JZS_1F", "10:05", now_dt=now + timedelta(minutes=5)
        )
        after_100m = estimate_poi_wait(
            conn, graph, "SHAHE_PRINT_JZS_1F", "11:40", now_dt=now + timedelta(minutes=100)
        )

    assert after_5m["wait_min"] > base["wait_min"]
    assert "有同学反馈" in after_5m["badge_text"]
    assert after_100m["last_report_ago_min"] is None


def test_tri_matching_pruning_and_ab_switch():
    """验证短空档自动剪枝来不及的任务，以及 A/B 对照组输出差异"""
    graph = campus_registry.get("SHAHE")
    tasks = [
        {
            "task_id": "t_long",
            "title": "去校医院开药(耗时太长)",
            "category": "ERRAND",
            "poi_category": "CLINIC",
            "est_duration_min": 25,
            "remaining_min": 25,
            "min_slice_min": 25,
            "is_splittable": False,
            "cognitive_load": "LOW",
            "status": "ACTIVE",
        },
        {
            "task_id": "t_print",
            "title": "教综S楼顺路自助打印",
            "category": "ERRAND",
            "poi_category": "PRINT_SHOP",
            "est_duration_min": 4,
            "remaining_min": 4,
            "min_slice_min": 4,
            "is_splittable": False,
            "cognitive_load": "LOW",
            "status": "ACTIVE",
        },
        {
            "task_id": "t_vocab",
            "title": "背15个六级单词",
            "category": "STUDY",
            "poi_category": None,
            "est_duration_min": 8,
            "remaining_min": 8,
            "min_slice_min": 5,
            "is_splittable": True,
            "cognitive_load": "MEDIUM",
            "status": "ACTIVE",
        },
    ]
    req = RecommendRequest(
        user_id="test_u",
        campus_code="SHAHE",
        start_node_id="SHAHE_JIAOZONG_S",
        start_floor=4,
        end_node_id="SHAHE_ZHIHUI",
        end_floor=2,
        gap_minutes=18,
        current_time="09:50",
        energy_mode="ERRAND",
    )

    res_t = compute_recommendations(req, graph, tasks, ab_group="TREATMENT")
    assert res_t.filtered_out_count >= 1
    returned_ids = [tid for c in res_t.cards for tid in c.task_ids]
    assert "t_long" not in returned_ids
    assert "t_print" in returned_ids

    res_c = compute_recommendations(req, graph, tasks, ab_group="CONTROL")
    assert res_c.ab_group == "CONTROL"
    assert len(res_c.cards) == 3


def test_fastapi_end_to_end_flow():
    """完整端到端 HTTP 接口测试：登录 -> 获取空档 -> 获取推荐 -> 众包反馈 -> .ics 日历流"""
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200

        r_login = client.post("/api/v1/auth/wx-login", json={"code": "pytest_demo_01", "campus_code": "SHAHE"})
        assert r_login.status_code == 200
        user = r_login.json()
        uid = user["user_id"]

        r_gaps = client.get(f"/api/v1/schedule/gaps?user_id={uid}")
        assert r_gaps.status_code == 200
        assert len(r_gaps.json()["gaps"]) >= 1

        r_rec = client.post(
            "/api/v1/recommend/cards",
            json={
                "user_id": uid,
                "campus_code": "SHAHE",
                "start_node_id": "SHAHE_JIAOZONG_S",
                "start_floor": 4,
                "end_node_id": "SHAHE_ZHIHUI",
                "end_floor": 3,
                "gap_minutes": 25,
                "current_time": "09:45",
                "energy_mode": "ERRAND",
            },
        )
        assert r_rec.status_code == 200
        data = r_rec.json()
        assert 1 <= len(data["cards"]) <= 3
        assert data["compute_ms"] < 200

        # 测试 .ics 日历订阅流
        cal_token = user["calendar_token"]
        r_ics = client.get(f"/api/v1/calendar/{cal_token}.ics")
        assert r_ics.status_code == 200
        assert "BEGIN:VCALENDAR" in r_ics.text
        assert "TRIGGER:-PT2M" in r_ics.text

        # 测试自定义任务异步拆解（含快递取件码自动提取）
        r_custom = client.post(
            "/api/v1/tasks/custom",
            json={"user_id": uid, "raw_text": "【菜鸟驿站】凭取件码 3-2-1048 到沙河驿站取件", "campus_code": "SHAHE"},
        )
        assert r_custom.status_code == 200
        assert r_custom.json()["parsed"]["poi_category"] == "EXPRESS"
        assert r_custom.json()["parsed"]["pickup_code"] == "3-2-1048"

        # 测试 10 秒文本课表解析导入
        r_sched = client.post(
            "/api/v1/schedule/import-text",
            json={
                "user_id": uid,
                "campus_code": "SHAHE",
                "raw_text": "周一 08:00-09:45 高等数学 教综S-402\n周一 10:10-11:50 程序设计 智慧楼305",
            },
        )
        assert r_sched.status_code == 200
        assert r_sched.json()["imported_count"] == 2

        # 测试个人步速系数校准与卡片换一换（exclude_task_ids + dismiss）
        r_speed = client.patch(f"/api/v1/users/{uid}", json={"walk_speed_factor": 0.85})
        assert r_speed.status_code == 200
        assert r_speed.json()["walk_speed_factor"] == 0.85

        first_tid = data["cards"][0]["task_ids"][0]
        r_dismiss = client.post("/api/v1/tasks/dismiss", json={"user_id": uid, "task_id": first_tid})
        assert r_dismiss.status_code == 200

        r_rec2 = client.post(
            "/api/v1/recommend/cards",
            json={
                "user_id": uid,
                "campus_code": "SHAHE",
                "start_node_id": "SHAHE_JIAOZONG_S",
                "start_floor": 4,
                "end_node_id": "SHAHE_ZHIHUI",
                "end_floor": 3,
                "gap_minutes": 25,
                "current_time": "09:45",
                "energy_mode": "ERRAND",
                "walk_speed_factor": 0.85,
                "exclude_task_ids": [first_tid],
            },
        )
        assert r_rec2.status_code == 200
        new_ids = [tid for c in r_rec2.json()["cards"] for tid in c["task_ids"]]
        assert first_tid not in new_ids

        # 测试本周正向战绩统计接口
        r_stats = client.get(f"/api/v1/users/{uid}/stats")
        assert r_stats.status_code == 200
        assert "reclaimed_minutes" in r_stats.json()


def test_qa_closing_window_and_onetime_ics():
    """QA 回归：验证 POI 临近闭馆(11:26 去 11:30 午休的综合办公楼)会被拒绝，且过期无 RRULE 课程被过滤"""
    from app.services.llm_parser import parse_wakeup_ics

    graph = campus_registry.get("SHAHE")
    assert graph.is_poi_open("SHAHE_ADMIN", "11:26", needed_min=0) is True
    assert graph.is_poi_open("SHAHE_ADMIN", "11:26", needed_min=8.0) is False

    sample_ics = """BEGIN:VCALENDAR
BEGIN:VEVENT
SUMMARY:两周前的一次性补课
DTSTART;TZID=Asia/Shanghai:20261101T080000
DTEND;TZID=Asia/Shanghai:20261101T093500
LOCATION:智慧教学楼-502
END:VEVENT
BEGIN:VEVENT
SUMMARY:本周正常在读课程
DTSTART;TZID=Asia/Shanghai:20260914T080000
DTEND;TZID=Asia/Shanghai:20260914T093500
RRULE:FREQ=WEEKLY;UNTIL=20270110T160000Z;INTERVAL=1
LOCATION:教学实验综合楼-N201
END:VEVENT
END:VCALENDAR"""
    slots = parse_wakeup_ics(sample_ics, "SHAHE", ref_date=datetime(2026, 12, 13, 12, 0))
    names = [s["course_name"] for s in slots]
    assert "本周正常在读课程" in names
    assert "两周前的一次性补课" not in names
