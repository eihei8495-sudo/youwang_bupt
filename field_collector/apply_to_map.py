"""
一键把手机采集导出的 bupt_shahe_field_*.json 自动合入 e:\雏雁\data\campus_bupt_shahe.json
功能：
  1. 对实测步行路段取双向均值，并用 Floyd-Warshall 最短路自动补全完整对称矩阵；
  2. 对实测电梯等待按楼宇计算课间高峰 P75 与平峰中位数；
  3. 对实测排队数据按时段汇总并更新先验潮汐排队基线。

用法：
  python e:\雏雁\field_collector\apply_to_map.py <导出的json路径>
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHAHE_JSON = PROJECT_ROOT / "data" / "campus_bupt_shahe.json"


def apply_field_data(field_json_path: Path) -> None:
    payload = json.loads(field_json_path.read_text(encoding="utf-8"))
    records = payload.get("records", [])
    campus = json.loads(SHAHE_JSON.read_text(encoding="utf-8"))

    # 1. 步行路段汇总 + Floyd-Warshall 补全
    edge_samples: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in records:
        if r.get("type") == "walk" and r.get("from_id") and r.get("to_id"):
            pair = tuple(sorted([r["from_id"], r["to_id"]]))
            edge_samples[pair].append(float(r["minutes"]))

    if edge_samples:
        walk_mat: dict[str, dict[str, float]] = campus["walk_matrix_min"]
        all_nodes = sorted(walk_mat.keys())
        dist: dict[str, dict[str, float]] = {u: {v: (0.0 if u == v else 999.0) for v in all_nodes} for u in all_nodes}

        # 先填入已有矩阵作为底座，再用实测均值直接覆盖实测边
        for u, nbrs in walk_mat.items():
            for v, val in nbrs.items():
                if u in dist and v in dist[u]:
                    dist[u][v] = float(val)
                    dist[v][u] = float(val)

        print(f"=== 实测步行边覆盖 ({len(edge_samples)} 条) ===")
        for (u, v), vals in edge_samples.items():
            mean_min = round(float(np.mean(vals)), 1)
            if u in dist and v in dist[u]:
                dist[u][v] = mean_min
                dist[v][u] = mean_min
                print(f"  {u} <-> {v}: {mean_min} 分钟 (样本数 {len(vals)})")

        # Floyd-Warshall 保证三角不等式并自动推算非相邻楼宇耗时
        for k in all_nodes:
            for i in all_nodes:
                for j in all_nodes:
                    cand = dist[i][k] + dist[k][j]
                    if cand < dist[i][j]:
                        dist[i][j] = round(cand, 1)

        # 写回上三角对称矩阵
        new_matrix = {}
        for idx_i, u in enumerate(all_nodes):
            new_matrix[u] = {v: round(dist[u][v], 1) for v in all_nodes[idx_i:]}
        campus["walk_matrix_min"] = new_matrix

    # 2. 电梯高峰 P75 / 平峰中位数更新
    elev_peak: dict[str, list[float]] = defaultdict(list)
    elev_off: dict[str, list[float]] = defaultdict(list)
    for r in records:
        if r.get("type") == "elevator" and r.get("building_id"):
            if r.get("period") == "课间高峰":
                elev_peak[r["building_id"]].append(float(r["minutes"]))
            else:
                elev_off[r["building_id"]].append(float(r["minutes"]))

    for bid, vals in elev_peak.items():
        if bid in campus["nodes"]:
            p75 = round(float(np.percentile(vals, 75)), 1)
            campus["nodes"][bid]["elevator_wait_peak_min"] = p75
            print(f"=== 电梯高峰 P75 更新: {bid} -> {p75} 分钟 (样本数 {len(vals)}) ===")

    for bid, vals in elev_off.items():
        if bid in campus["nodes"]:
            med = round(float(np.median(vals)), 1)
            campus["nodes"][bid]["elevator_wait_offpeak_min"] = med
            print(f"=== 电梯平峰中位数更新: {bid} -> {med} 分钟 (样本数 {len(vals)}) ===")

    # 3. 排队数据更新 default 基线
    queue_samples: dict[str, list[float]] = defaultdict(list)
    for r in records:
        if r.get("type") == "queue" and r.get("poi_id"):
            queue_samples[r["poi_id"]].append(float(r["minutes"]))

    for pid, vals in queue_samples.items():
        if pid in campus["nodes"]:
            avg_q = round(float(np.mean(vals)), 1)
            campus["nodes"][pid].setdefault("tidal_wait_min", {})["default"] = avg_q
            print(f"=== POI 排队均值更新: {pid} -> {avg_q} 分钟 (样本数 {len(vals)}) ===")

    SHAHE_JSON.write_text(json.dumps(campus, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n✅ 已成功将实测数据合入: {SHAHE_JSON}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python apply_to_map.py <手机导出的json文件路径>")
        sys.exit(1)
    apply_field_data(Path(sys.argv[1]))
