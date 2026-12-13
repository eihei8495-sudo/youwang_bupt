"""
《邮往直前》(YouWang) 蒙特卡洛校园智能体仿真评估脚本
可直接用于结项报告与答辩 PPT：对比 4 种策略在 500 名北邮虚拟学生一周课间空档中的表现：
  1. Random (随机选做)
  2. DDL-First (传统待办清单：仅按截止期紧迫度)
  3. Greedy-Nearest (仅按离起点最近距离)
  4. YouWang Tri-Match (本项目：三维时空顺路 + 潮汐排队规避 + 脑力匹配)
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.engine.campus_graph import campus_registry
from app.engine.recommender import compute_recommendations
from app.schemas import RecommendRequest

# 设置中文字体，避免 Windows 下图表乱码
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def generate_student_week(rng: np.random.Generator, campus_code: str, templates: list[dict]) -> tuple[list[dict], list[dict]]:
    """为 1 名虚拟北邮学生生成一周 14 个课间空档 + 18 项待办任务池"""
    if campus_code == "BENBU":
        buildings = ["BENBU_JIAO3", "BENBU_JIAO4", "BENBU_JIAO2", "BENBU_LIBRARY", "BENBU_CANTEEN"]
    else:
        buildings = ["SHAHE_JIAOZONG_S", "SHAHE_JIAOZONG_N", "SHAHE_ZHIHUI", "SHAHE_LIBRARY", "SHAHE_CANTEEN"]

    gap_times = ["09:45", "11:50", "15:10", "17:20", "18:00"]
    gaps = []
    for i in range(14):
        s_b = str(rng.choice(buildings[:3]))
        e_b = str(rng.choice(buildings))
        gaps.append(
            {
                "start_node_id": s_b,
                "start_floor": int(rng.integers(1, 7)),
                "end_node_id": e_b,
                "end_floor": int(rng.integers(1, 6)),
                "gap_minutes": int(rng.choice([15, 20, 25, 30, 40], p=[0.20, 0.30, 0.25, 0.15, 0.10])),
                "current_time": str(rng.choice(gap_times)),
                "energy_mode": str(rng.choice(["ERRAND", "STUDY", "RECOVERY"], p=[0.50, 0.30, 0.20])),
            }
        )

    now = datetime(2026, 11, 10, 9, 0, 0)
    chosen_idx = rng.choice(len(templates), size=18, replace=False)
    tasks = []
    for k, idx in enumerate(chosen_idx):
        tpl = templates[int(idx)]
        ddl = (now + timedelta(hours=int(rng.integers(4, 96)))).isoformat(timespec="seconds") if rng.random() < 0.6 else None
        tasks.append(
            {
                "task_id": f"sim_t_{k}",
                "title": tpl["title"],
                "category": tpl["category"],
                "poi_category": tpl.get("poi_category"),
                "target_poi_id": None,
                "est_duration_min": int(tpl["default_duration_min"]),
                "remaining_min": int(tpl["default_duration_min"]),
                "min_slice_min": int(tpl.get("min_slice_min", tpl["default_duration_min"])),
                "is_splittable": bool(tpl.get("is_splittable", False)),
                "is_recurring": bool(tpl.get("is_recurring", False)),
                "cognitive_load": tpl.get("cognitive_load", "LOW"),
                "deadline": ddl,
                "status": "ACTIVE",
            }
        )
    return gaps, tasks


def eval_actual_execution(graph, gap: dict, task: dict, poi_id: str | None, rng: np.random.Generator) -> tuple[bool, float, bool]:
    """
    模拟真实世界执行（含随机排队波动 ±25%）：
    返回: (是否完成, 绕路步行分钟数, 是否导致下节课迟到)
    """
    hhmm = gap["current_time"]
    direct = graph.direct_travel_min(
        gap["start_node_id"], gap["start_floor"], gap["end_node_id"], gap["end_floor"], hhmm
    )
    total_travel = graph.via_poi_travel_min(
        gap["start_node_id"], gap["start_floor"], poi_id, gap["end_node_id"], gap["end_floor"], hhmm
    )
    detour = max(0.0, total_travel - direct)
    base_wait = graph.prior_tidal_wait_min(poi_id, hhmm)
    real_wait = max(0.0, base_wait * float(rng.uniform(0.8, 1.25)))
    work = float(task["est_duration_min"])

    if poi_id and not graph.is_poi_open(poi_id, hhmm):
        return False, detour, False

    total_used = total_travel + real_wait + work + 1.0
    is_late = total_used > gap["gap_minutes"]
    # 若迟到风险超过 3 分钟，学生会在半路被迫放弃任务赶去上课
    completed = total_used <= (gap["gap_minutes"] + 2.0)
    return completed, detour, is_late


def run_simulation(num_students: int = 500, campus_code: str = "SHAHE", seed: int = 42) -> dict:
    rng = np.random.default_rng(seed)
    graph = campus_registry.get(campus_code)
    templates = json.loads((PROJECT_ROOT / "data" / "preset_tasks_50.json").read_text(encoding="utf-8"))

    strategies = ["Random", "DDL-First", "Greedy-Nearest", "YouWang-TriMatch"]
    stats = {
        s: {"completed": 0, "attempts": 0, "late_count": 0, "total_detour_min": 0.0}
        for s in strategies
    }

    for stu_idx in range(num_students):
        gaps, base_tasks = generate_student_week(rng, campus_code, templates)

        for strat in strategies:
            tasks = [dict(t) for t in base_tasks]
            for gap in gaps:
                active = [t for t in tasks if t["status"] == "ACTIVE"]
                if not active:
                    break

                chosen_task = None
                chosen_poi = None

                if strat == "Random":
                    chosen_task = active[int(rng.integers(0, len(active)))]
                    if chosen_task["poi_category"]:
                        pois = graph.list_pois_by_category(chosen_task["poi_category"])
                        chosen_poi = pois[0]["id"] if pois else None

                elif strat == "DDL-First":
                    active_sorted = sorted(active, key=lambda t: t["deadline"] or "9999-12-31")
                    chosen_task = active_sorted[0]
                    if chosen_task["poi_category"]:
                        pois = graph.list_pois_by_category(chosen_task["poi_category"])
                        chosen_poi = pois[0]["id"] if pois else None

                elif strat == "Greedy-Nearest":
                    best_d = 1e9
                    for t in active:
                        if not t["poi_category"]:
                            d, pid = 0.0, None
                        else:
                            pois = graph.list_pois_by_category(t["poi_category"])
                            pid = pois[0]["id"] if pois else None
                            d = graph.plane_walk_min(gap["start_node_id"], pid) if pid else 0.0
                        if d < best_d:
                            best_d, chosen_task, chosen_poi = d, t, pid

                elif strat == "YouWang-TriMatch":
                    req = RecommendRequest(
                        user_id=f"sim_{stu_idx}",
                        campus_code=campus_code,
                        **gap,
                    )
                    res = compute_recommendations(req, graph, active, ab_group="TREATMENT")
                    if res.cards:
                        top_card = res.cards[0]
                        chosen_poi = top_card.poi_id
                        chosen_task = next((t for t in active if t["task_id"] == top_card.task_ids[0]), None)

                if chosen_task is None:
                    continue

                stats[strat]["attempts"] += 1
                completed, detour, is_late = eval_actual_execution(graph, gap, chosen_task, chosen_poi, rng)
                stats[strat]["total_detour_min"] += detour
                if is_late:
                    stats[strat]["late_count"] += 1
                if completed:
                    stats[strat]["completed"] += 1
                    if not chosen_task["is_recurring"]:
                        chosen_task["status"] = "DONE"

    summary = {}
    for s, d in stats.items():
        att = max(1, d["attempts"])
        summary[s] = {
            "weekly_completed_per_student": round(d["completed"] / num_students, 2),
            "success_rate_pct": round(100.0 * d["completed"] / att, 1),
            "late_risk_pct": round(100.0 * d["late_count"] / att, 1),
            "avg_detour_min": round(d["total_detour_min"] / att, 2),
        }
    return summary


def save_chart(summary: dict, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    labels = ["随机选择", "传统待办\n(DDL优先)", "最近距离贪心", "邮往直前\n(三元匹配)"]
    keys = ["Random", "DDL-First", "Greedy-Nearest", "YouWang-TriMatch"]

    comp = [summary[k]["weekly_completed_per_student"] for k in keys]
    late = [summary[k]["late_risk_pct"] for k in keys]
    detour = [summary[k]["avg_detour_min"] for k in keys]

    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.4), dpi=160)
    colors = ["#94A3B8", "#60A5FA", "#F59E0B", "#1D4ED8"]

    axes[0].bar(labels, comp, color=colors, width=0.55)
    axes[0].set_title("人均每周碎片任务完成数（越高越好）", fontsize=11, fontweight="bold")
    axes[0].set_ylabel("完成任务数 / 周")
    for i, v in enumerate(comp):
        axes[0].text(i, v + 0.2, f"{v:.1f}", ha="center", fontsize=10, fontweight="bold")

    axes[1].bar(labels, late, color=colors, width=0.55)
    axes[1].set_title("课间超时/迟到风险率（越低越好）", fontsize=11, fontweight="bold")
    axes[1].set_ylabel("迟到风险率 (%)")
    for i, v in enumerate(late):
        axes[1].text(i, v + 0.5, f"{v:.1f}%", ha="center", fontsize=10, fontweight="bold")

    axes[2].bar(labels, detour, color=colors, width=0.55)
    axes[2].set_title("单次任务平均绕路耗时（越低越好）", fontsize=11, fontweight="bold")
    axes[2].set_ylabel("平均绕路 (分钟)")
    for i, v in enumerate(detour):
        axes[2].text(i, v + 0.08, f"{v:.2f}m", ha="center", fontsize=10, fontweight="bold")

    plt.suptitle("《邮往直前》500 名北邮虚拟学生一周蒙特卡洛仿真对比", fontsize=13, fontweight="bold", y=1.02)
    plt.tight_layout()
    plt.savefig(out_path, bbox_inches="tight")
    plt.close()


if __name__ == "__main__":
    result = run_simulation(num_students=500, campus_code="SHAHE", seed=2026)
    print("\n=== 500 名北邮沙河校区虚拟学生一周仿真结果 ===")
    for strat, metrics in result.items():
        print(
            f"{strat:18s} | 周均完成: {metrics['weekly_completed_per_student']:5.2f} 项 | "
            f"成功率: {metrics['success_rate_pct']:5.1f}% | "
            f"迟到风险: {metrics['late_risk_pct']:5.1f}% | "
            f"平均绕路: {metrics['avg_detour_min']:4.2f} 分钟"
        )
    chart_file = PROJECT_ROOT / "simulation" / "output" / "strategy_comparison.png"
    save_chart(result, chart_file)
    print(f"\n高清对比图已生成: {chart_file}")
