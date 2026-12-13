"""校园“时效地图”：先验潮汐基线 + 指数时间衰减 EMA 众包融合服务"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime
from typing import Optional

from .campus_graph import CampusGraph, hhmm_to_minutes

WAIT_LEVEL_TO_MIN = {
    "FREE": 0.5,
    "MODERATE": 3.5,
    "CROWDED": 8.0,
}

# 时间衰减半衰常数（分钟）与 EMA 平滑系数
DECAY_TAU_MIN = 25.0
EMA_ALPHA = 0.40


def hhmm_to_bucket(hhmm: str) -> int:
    """将 HH:MM 映射为 0..95 的 15 分钟时间桶"""
    return hhmm_to_minutes(hhmm) // 15


def wait_min_to_level(wait_min: float) -> str:
    if wait_min <= 2.2:
        return "FREE"
    if wait_min <= 5.5:
        return "MODERATE"
    return "CROWDED"


def record_crowd_feedback(
    conn: sqlite3.Connection,
    campus_code: str,
    poi_id: str,
    wait_level: str,
    hhmm: Optional[str] = None,
    now_dt: Optional[datetime] = None,
) -> dict:
    """写入一条完全脱敏的众包排队反馈（不含任何 user_id）"""
    now_dt = now_dt or datetime.now()
    hhmm = hhmm or now_dt.strftime("%H:%M")
    bucket = hhmm_to_bucket(hhmm)
    mapped_min = WAIT_LEVEL_TO_MIN.get(wait_level, 3.0)

    conn.execute(
        """
        INSERT INTO crowd_feedbacks (campus_code, poi_id, time_bucket, wait_level, mapped_wait_min, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (campus_code, poi_id, bucket, wait_level, mapped_min, now_dt.isoformat(timespec="seconds")),
    )
    return {
        "campus_code": campus_code,
        "poi_id": poi_id,
        "time_bucket": bucket,
        "wait_level": wait_level,
        "mapped_wait_min": mapped_min,
    }


def estimate_poi_wait(
    conn: Optional[sqlite3.Connection],
    graph: CampusGraph,
    poi_id: Optional[str],
    hhmm: str,
    now_dt: Optional[datetime] = None,
) -> dict:
    """
    融合计算指定 POI 当前预计排队耗时与轻社交信任背书：
        T_wait = gamma(dt) * Y_EMA + (1 - gamma(dt)) * mu_0(poi, time)
    """
    if not poi_id:
        return {
            "wait_min": 0.0,
            "crowd_level": "FREE",
            "badge_text": "座位/线上即可完成 · 无需排队",
            "last_report_ago_min": None,
        }

    prior_min = graph.prior_tidal_wait_min(poi_id, hhmm)
    now_dt = now_dt or datetime.now()

    if conn is None:
        lvl = wait_min_to_level(prior_min)
        return {
            "wait_min": round(prior_min, 1),
            "crowd_level": lvl,
            "badge_text": _prior_badge(lvl),
            "last_report_ago_min": None,
        }

    # 读取最近 90 分钟内的最多 10 条众包反馈（由旧到新迭代计算 EMA）
    rows = conn.execute(
        """
        SELECT wait_level, mapped_wait_min, created_at
        FROM crowd_feedbacks
        WHERE campus_code = ? AND poi_id = ?
        ORDER BY id DESC
        LIMIT 10
        """,
        (graph.campus_code, poi_id),
    ).fetchall()

    recent_samples: list[tuple[float, float, str]] = []
    for row in reversed(rows):
        try:
            ts = datetime.fromisoformat(row["created_at"])
        except ValueError:
            continue
        age_min = max(0.0, (now_dt - ts).total_seconds() / 60.0)
        if age_min <= 90.0:
            recent_samples.append((age_min, float(row["mapped_wait_min"]), row["wait_level"]))

    if not recent_samples:
        lvl = wait_min_to_level(prior_min)
        return {
            "wait_min": round(prior_min, 1),
            "crowd_level": lvl,
            "badge_text": _prior_badge(lvl),
            "last_report_ago_min": None,
        }

    # 计算 EMA 观测值
    y_ema = prior_min
    for _, val, _ in recent_samples:
        y_ema = (1.0 - EMA_ALPHA) * y_ema + EMA_ALPHA * val

    latest_age_min, _, latest_level = recent_samples[-1]
    gamma = math.exp(-latest_age_min / DECAY_TAU_MIN)
    fused_min = round(gamma * y_ema + (1.0 - gamma) * prior_min, 1)
    fused_level = wait_min_to_level(fused_min)

    ago_int = max(1, int(round(latest_age_min)))
    level_zh = {"FREE": "无需排队", "MODERATE": "小排一会儿", "CROWDED": "排队较长"}.get(
        latest_level, "状态已更新"
    )
    icon = {"FREE": "🟢", "MODERATE": "🟡", "CROWDED": "🔴"}.get(fused_level, "🟢")
    badge = f"{icon} {ago_int}分钟前有同学反馈：{level_zh}"

    return {
        "wait_min": fused_min,
        "crowd_level": fused_level,
        "badge_text": badge,
        "last_report_ago_min": ago_int,
    }


def _prior_badge(level: str) -> str:
    if level == "FREE":
        return "🟢 该时段通常空闲 · 预计不排队"
    if level == "MODERATE":
        return "🟡 该时段小幅排队 · 约 3-5 分钟"
    return "🔴 该时段处于潮汐高峰 · 建议错峰"
