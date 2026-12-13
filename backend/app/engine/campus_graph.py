"""校园三维空间图与垂直交通耗时模型（支持多校区配置热加载）"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from ..config import DATA_DIR


def hhmm_to_minutes(hhmm: str) -> int:
    h, m = hhmm.strip().split(":")
    return int(h) * 60 + int(m)


def minutes_to_hhmm(total_minutes: int) -> str:
    total_minutes = total_minutes % (24 * 60)
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


class CampusGraph:
    """单校区三维空间图：平面步行矩阵 + 垂直电梯高峰惩罚 + 营业时间窗"""

    STAIR_MIN_PER_FLOOR = 0.42
    ELEVATOR_MIN_PER_FLOOR = 0.12

    def __init__(self, config_data: dict):
        self.campus_code: str = config_data["campus_code"]
        self.campus_name: str = config_data["campus_name"]
        self.nodes: dict[str, dict] = config_data["nodes"]
        self.peak_windows: list[tuple[int, int]] = [
            (hhmm_to_minutes(w[0]), hhmm_to_minutes(w[1]))
            for w in config_data.get("elevator_peak_windows", [])
        ]

        # 构建对称平面步行耗时字典（以 parent_building 为键）
        self.walk_matrix: dict[str, dict[str, float]] = {}
        raw_matrix: dict[str, dict[str, float]] = config_data.get("walk_matrix_min", {})
        for u, nbrs in raw_matrix.items():
            self.walk_matrix.setdefault(u, {})[u] = 0.0
            for v, cost in nbrs.items():
                self.walk_matrix.setdefault(u, {})[v] = float(cost)
                self.walk_matrix.setdefault(v, {})[u] = float(cost)

    def get_node(self, node_id: str) -> Optional[dict]:
        return self.nodes.get(node_id)

    def get_node_name(self, node_id: str) -> str:
        node = self.nodes.get(node_id)
        return node["short_name"] if node else node_id

    def list_buildings(self) -> list[dict]:
        return [
            {
                "id": n["id"],
                "name": n["name"],
                "short_name": n["short_name"],
                "type": n["type"],
                "categories": n.get("categories", []),
            }
            for n in self.nodes.values()
        ]

    def list_pois_by_category(self, poi_category: str) -> list[dict]:
        return [
            n
            for n in self.nodes.values()
            if poi_category in n.get("categories", [])
        ]

    def list_timemap_pois(self) -> list[dict]:
        return [
            n
            for n in self.nodes.values()
            if n.get("type") == "POI" or n.get("tidal_wait_min")
        ]

    def is_elevator_peak(self, hhmm: str) -> bool:
        t = hhmm_to_minutes(hhmm)
        return any(start <= t <= end for start, end in self.peak_windows)

    def is_poi_open(self, node_id: str, hhmm: str, needed_min: float = 0.0) -> bool:
        """校验当前出发并在预计完成耗时 needed_min 后，POI 仍处于营业时间窗内"""
        node = self.nodes.get(node_id)
        if not node:
            return False
        t_start = hhmm_to_minutes(hhmm)
        t_finish = t_start + max(0.0, float(needed_min))
        windows = []
        if "open_hours" in node and len(node["open_hours"]) == 2:
            windows.append(node["open_hours"])
        if "open_hours_2" in node and len(node["open_hours_2"]) == 2:
            windows.append(node["open_hours_2"])
        if not windows:
            return True
        return any(
            hhmm_to_minutes(w[0]) <= t_start and t_finish <= hhmm_to_minutes(w[1])
            for w in windows
        )

    def plane_walk_min(self, node_a: str, node_b: str) -> float:
        if node_a == node_b:
            return 0.0
        na = self.nodes.get(node_a)
        nb = self.nodes.get(node_b)
        ba = na["parent_building"] if na else node_a
        bb = nb["parent_building"] if nb else node_b
        if ba == bb:
            return 0.3  # 同楼宇内部水平穿行时间
        return self.walk_matrix.get(ba, {}).get(bb, 5.0)

    def vertical_min(self, building_id: str, floor_from: int, floor_to: int, hhmm: str) -> float:
        delta = abs(int(floor_from) - int(floor_to))
        if delta == 0:
            return 0.0
        b = self.nodes.get(building_id)
        stair_time = self.STAIR_MIN_PER_FLOOR * delta
        if not b or not b.get("has_elevator", False):
            return round(stair_time, 2)
        wait = (
            float(b.get("elevator_wait_peak_min", 2.0))
            if self.is_elevator_peak(hhmm)
            else float(b.get("elevator_wait_offpeak_min", 0.7))
        )
        elev_time = wait + self.ELEVATOR_MIN_PER_FLOOR * delta
        return round(min(stair_time, elev_time), 2)

    def direct_travel_min(
        self,
        start_node: str,
        start_floor: int,
        end_node: str,
        end_floor: int,
        hhmm: str,
        walk_speed_factor: float = 1.0,
    ) -> float:
        """从起点教室直接前往下一节课教室的三维耗时（含上下楼与个人步速校准）"""
        speed = max(0.7, min(1.35, float(walk_speed_factor or 1.0)))
        ns = self.nodes.get(start_node)
        ne = self.nodes.get(end_node)
        bs = ns["parent_building"] if ns else start_node
        be = ne["parent_building"] if ne else end_node
        if bs == be:
            return round(self.vertical_min(bs, start_floor, end_floor, hhmm) + 0.3 / speed, 2)
        t_down = self.vertical_min(bs, start_floor, 1, hhmm)
        t_walk = self.plane_walk_min(bs, be) / speed
        t_up = self.vertical_min(be, 1, end_floor, hhmm)
        return round(t_down + t_walk + t_up, 2)

    def leg_to_end_min(
        self,
        poi_id: Optional[str],
        start_node: str,
        start_floor: int,
        end_node: str,
        end_floor: int,
        hhmm: str,
        walk_speed_factor: float = 1.0,
    ) -> float:
        """从任务执行地（若为无地点任务则在起点）赶往下一节课教室的耗时（用于防迟到红线）"""
        if not poi_id:
            return self.direct_travel_min(start_node, start_floor, end_node, end_floor, hhmm, walk_speed_factor)
        np_node = self.nodes.get(poi_id)
        poi_floor = int(np_node.get("floor", 1)) if np_node else 1
        return self.direct_travel_min(poi_id, poi_floor, end_node, end_floor, hhmm, walk_speed_factor)

    def via_poi_travel_min(
        self,
        start_node: str,
        start_floor: int,
        poi_id: Optional[str],
        end_node: str,
        end_floor: int,
        hhmm: str,
        walk_speed_factor: float = 1.0,
    ) -> float:
        """从起点教室 -> 经停任务点 POI -> 到达下节课教室的总三维交通耗时（同楼自动合并动线）"""
        if not poi_id:
            return self.direct_travel_min(start_node, start_floor, end_node, end_floor, hhmm, walk_speed_factor)
        np_node = self.nodes.get(poi_id)
        poi_floor = int(np_node.get("floor", 1)) if np_node else 1
        leg1 = self.direct_travel_min(start_node, start_floor, poi_id, poi_floor, hhmm, walk_speed_factor)
        leg2 = self.direct_travel_min(poi_id, poi_floor, end_node, end_floor, hhmm, walk_speed_factor)
        return round(leg1 + leg2, 2)

    def prior_tidal_wait_min(self, poi_id: Optional[str], hhmm: str) -> float:
        """查询该 POI 在当前时段的先验潮汐排队耗时"""
        if not poi_id:
            return 0.0
        node = self.nodes.get(poi_id)
        if not node:
            return 0.0
        tidal: dict = node.get("tidal_wait_min", {})
        t = hhmm_to_minutes(hhmm)
        for key, val in tidal.items():
            if key == "default":
                continue
            if "-" in key:
                s_str, e_str = key.split("-")
                if hhmm_to_minutes(s_str) <= t <= hhmm_to_minutes(e_str):
                    return float(val)
        return float(tidal.get("default", 1.0))


class CampusRegistry:
    """多校区配置注册中心（替换 JSON 即可迁移至任意高校）"""

    def __init__(self, data_dir: Path = DATA_DIR):
        self._graphs: dict[str, CampusGraph] = {}
        self._load_all(data_dir)

    def _load_all(self, data_dir: Path) -> None:
        for json_file in sorted(data_dir.glob("campus_*.json")):
            data = json.loads(json_file.read_text(encoding="utf-8"))
            graph = CampusGraph(data)
            self._graphs[graph.campus_code] = graph

    def get(self, campus_code: str) -> CampusGraph:
        if campus_code not in self._graphs:
            # 兜底返回第一个已加载校区
            return next(iter(self._graphs.values()))
        return self._graphs[campus_code]

    def list_campuses(self) -> list[dict]:
        return [
            {"campus_code": g.campus_code, "campus_name": g.campus_name}
            for g in self._graphs.values()
        ]


campus_registry = CampusRegistry()
