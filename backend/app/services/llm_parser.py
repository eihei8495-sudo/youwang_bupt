"""自然语言模糊待办异步拆解（支持 DeepSeek/OpenAI JSON Mode + 本地规则零依赖兜底）及课表空档切分器"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Optional

import httpx

from ..config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from ..engine.campus_graph import CampusGraph, hhmm_to_minutes

SYSTEM_PROMPT = """你是北京邮电大学校园碎片时间助手的任务结构化解析器。
请将学生输入的自然语言待办拆解为严格 JSON，包含以下字段：
- clean_title: 简洁动词开头的标题（不超过22字）
- category: 四选一 ERRAND / STUDY / LIFE / RECOVERY
- poi_category: 地点类型，可选 EXPRESS / PRINT_SHOP / ADMIN / LIBRARY / CANTEEN / VENDING / COFFEE / MART / CLINIC / OUTDOOR / DORM / null
- estimated_minutes: 整数(2-40)
- is_splittable: 布尔值（如背单词、看论文、刷题可拆分；取快递、打印不可拆分）
- is_interruptible: 布尔值
- cognitive_load: 三选一 LOW / MEDIUM / HIGH
- deadline_hours_from_now: 若提到截止时间（如“今天下午”“明天前”“周五前”）输出距今大致小时数，否则 null
只输出合法 JSON，不要任何多余文本。"""


def extract_pickup_code(raw_text: str) -> Optional[str]:
    """从菜鸟/京东/顺丰短信或待办文本中自动提取取件码（如 3-2-1048、A12-304）"""
    patterns = [
        r"(?:取件码|提货码|提取码|凭码|凭)[：:\s]*([A-Za-z0-9]{1,4}(?:-[A-Za-z0-9]{1,5}){1,3})",
        r"(?:取件码|提货码|提取码)[：:\s]*([A-Za-z0-9]{4,10})",
        r"\b(\d{1,2}-\d{1,2}-\d{3,5})\b",
    ]
    for pat in patterns:
        m = re.search(pat, raw_text, re.IGNORECASE)
        if m:
            return m.group(1).upper()
    return None


def parse_task_with_rules(raw_text: str) -> dict:
    """高精度中文规则解析器（离线/无 API Key 时的零延迟兜底，支持快递取件码自动提取）"""
    text = raw_text.strip()
    pickup_code = extract_pickup_code(text)
    category = "ERRAND"
    poi_category: Optional[str] = None
    est_min = 8
    is_splittable = False
    is_interruptible = True
    cognitive_load = "LOW"

    # 匹配显式时长，如“15分钟”“半小时”
    m_min = re.search(r"(\d+)\s*(?:分钟|min|分)", text, re.IGNORECASE)
    if m_min:
        est_min = max(2, min(45, int(m_min.group(1))))
    elif "半小时" in text:
        est_min = 30

    # 语义关键词映射
    if pickup_code or any(k in text for k in ["快递", "驿站", "包裹", "取件", "寄件"]):
        category, poi_category, est_min = "ERRAND", "EXPRESS", 4
        is_interruptible = False
        if pickup_code and "快递" not in text and "驿站" not in text:
            text = f"菜鸟驿站取快递 ({pickup_code})"
    elif any(k in text for k in ["打印", "复印", "装订"]):
        category, poi_category, est_min = "ERRAND", "PRINT_SHOP", 5
        is_interruptible = False
    elif any(k in text for k in ["盖章", "交材料", "交表", "签字", "辅导员", "教务", "请假", "校园卡"]):
        category, poi_category, est_min = "ERRAND", "ADMIN", 6
        is_interruptible = False
    elif any(k in text for k in ["借书", "还书", "图书馆"]):
        category, poi_category, est_min = "ERRAND", "LIBRARY", 5
        is_interruptible = False
    elif any(k in text for k in ["医务室", "校医院", "开药", "看病"]):
        category, poi_category, est_min = "ERRAND", "CLINIC", 10
        is_interruptible = False
    elif any(k in text for k in ["咖啡", "瑞幸", "拿铁", "美式"]):
        category, poi_category, est_min = "LIFE", "COFFEE", 3
        is_interruptible = False
    elif any(k in text for k in ["超市", "买笔", "文具", "纸巾", "零食", "日用品"]):
        category, poi_category, est_min = "LIFE", "MART", 6
        is_interruptible = False
    elif any(k in text for k in ["买水", "饮料", "售货机", "充电宝"]):
        category, poi_category, est_min = "LIFE", "VENDING", 2
        is_interruptible = False
    elif any(k in text for k in ["食堂", "吃饭", "打包", "早饭", "午饭"]):
        category, poi_category, est_min = "LIFE", "CANTEEN", 8
        is_interruptible = False
    elif any(k in text for k in ["单词", "听力", "阅读", "论文", "错题", "复习", "预习", "算法", "作业", "代码", "高数", "英语", "六级", "四级"]):
        category, poi_category = "STUDY", None
        is_splittable = True
        cognitive_load = "HIGH" if any(k in text for k in ["听力", "论文", "高数", "算法", "阅读"]) else "MEDIUM"
        if not m_min:
            est_min = 12
    elif any(k in text for k in ["散步", "休息", "远眺", "拉伸", "冥想", "发呆", "晒太阳", "午休"]):
        category, poi_category = "RECOVERY", ("OUTDOOR" if any(k in text for k in ["散步", "晒太阳", "操场"]) else None)
        is_splittable = True
        if not m_min:
            est_min = 6

    # 简单截止时间识别
    deadline_iso: Optional[str] = None
    now = datetime.now()
    if any(k in text for k in ["今天", "今晚", "下课前", "下午前"]):
        deadline_iso = (now + timedelta(hours=6)).isoformat(timespec="seconds")
    elif "明天" in text:
        deadline_iso = (now + timedelta(hours=24)).isoformat(timespec="seconds")
    elif any(k in text for k in ["本周", "周五", "这周"]):
        deadline_iso = (now + timedelta(hours=48)).isoformat(timespec="seconds")

    return {
        "clean_title": f"驿站取快递 ({pickup_code})" if pickup_code and len(text) > 22 else text[:24],
        "category": category,
        "poi_category": poi_category,
        "est_duration_min": est_min,
        "min_slice_min": max(3, min(est_min, 5)) if is_splittable else est_min,
        "is_splittable": is_splittable,
        "is_interruptible": is_interruptible,
        "cognitive_load": cognitive_load,
        "pickup_code": pickup_code,
        "deadline": deadline_iso,
        "parser_source": "RULE_ENGINE",
    }


async def parse_task_async(raw_text: str) -> dict:
    """优先调用 LLM JSON Mode；无 Key 或超时时无缝降级到本地中文规则解析"""
    fallback = parse_task_with_rules(raw_text)
    if not LLM_API_KEY:
        return fallback

    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(
                f"{LLM_BASE_URL.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {LLM_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": LLM_MODEL,
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": raw_text},
                    ],
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)

            est = max(2, min(45, int(parsed.get("estimated_minutes", fallback["est_duration_min"]))))
            is_split = bool(parsed.get("is_splittable", fallback["is_splittable"]))
            ddl_hours = parsed.get("deadline_hours_from_now")
            ddl_iso = (
                (datetime.now() + timedelta(hours=float(ddl_hours))).isoformat(timespec="seconds")
                if ddl_hours is not None
                else fallback["deadline"]
            )
            return {
                "clean_title": str(parsed.get("clean_title") or fallback["clean_title"])[:24],
                "category": parsed.get("category") or fallback["category"],
                "poi_category": parsed.get("poi_category"),
                "est_duration_min": est,
                "min_slice_min": max(3, min(est, 5)) if is_split else est,
                "is_splittable": is_split,
                "is_interruptible": bool(parsed.get("is_interruptible", True)),
                "cognitive_load": parsed.get("cognitive_load") or fallback["cognitive_load"],
                "pickup_code": fallback.get("pickup_code"),
                "deadline": ddl_iso,
                "parser_source": "LLM_API",
            }
    except Exception:
        return fallback


def _merge_busy_intervals(day_slots: list[dict]) -> list[dict]:
    """
    区间合并（Merge Intervals）：
    将同一天有时间重叠/嵌套的课程合并为连续忙碌块，
    离开楼宇与楼层锁定为【最晚结束】那门课的教室，彻底杜绝虚假空档。
    """
    if not day_slots:
        return []
    ordered = sorted(day_slots, key=lambda s: (hhmm_to_minutes(s["start_time"]), hhmm_to_minutes(s["end_time"])))
    merged: list[dict] = [dict(ordered[0])]

    for cur in ordered[1:]:
        prev = merged[-1]
        prev_end = hhmm_to_minutes(prev["end_time"])
        cur_start = hhmm_to_minutes(cur["start_time"])
        cur_end = hhmm_to_minutes(cur["end_time"])
        if cur_start <= prev_end:
            # 发生重叠/嵌套：合并区间，以最晚下课的课程作为离开节点
            if cur_end > prev_end:
                prev["end_time"] = cur["end_time"]
                prev["building_node_id"] = cur["building_node_id"]
                prev["floor"] = cur.get("floor", 1)
                prev["course_name"] = cur["course_name"]
            if cur.get("course_intensity") == "HIGH":
                prev["course_intensity"] = "HIGH"
        else:
            merged.append(dict(cur))
    return merged


def detect_schedule_conflicts(slots: list[dict], graph: CampusGraph) -> list[dict]:
    """检测同一天时间有重叠的冲突课程簇（如补修/免听冲突），供用户一键选定实际要上的课"""
    conflicts: list[dict] = []
    by_day: dict[int, list[dict]] = {}
    for s in slots:
        by_day.setdefault(int(s.get("weekday", 1)), []).append(s)

    day_names = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    for wd in sorted(by_day.keys()):
        ordered = sorted(by_day[wd], key=lambda s: (hhmm_to_minutes(s["start_time"]), hhmm_to_minutes(s["end_time"])))
        cluster: list[dict] = []
        cluster_end = -1

        for s in ordered:
            st = hhmm_to_minutes(s["start_time"])
            et = hhmm_to_minutes(s["end_time"])
            if not cluster:
                cluster = [s]
                cluster_end = et
            elif st < cluster_end:
                cluster.append(s)
                cluster_end = max(cluster_end, et)
            else:
                if len(cluster) > 1:
                    conflicts.append(_format_conflict_cluster(wd, day_names[wd], cluster, graph))
                cluster = [s]
                cluster_end = et
        if len(cluster) > 1:
            conflicts.append(_format_conflict_cluster(wd, day_names[wd], cluster, graph))
    return conflicts


def _format_conflict_cluster(wd: int, day_label: str, cluster: list[dict], graph: CampusGraph) -> dict:
    start_min = min(hhmm_to_minutes(c["start_time"]) for c in cluster)
    end_max = max(hhmm_to_minutes(c["end_time"]) for c in cluster)
    time_range = f"{start_min // 60:02d}:{start_min % 60:02d}-{end_max // 60:02d}:{end_max % 60:02d}"
    return {
        "conflict_id": f"conf_{wd}_{start_min}",
        "weekday": wd,
        "day_label": day_label,
        "time_range": time_range,
        "courses": [
            {
                "slot_id": c.get("id"),
                "course_name": c["course_name"],
                "start_time": c["start_time"],
                "end_time": c["end_time"],
                "building_node_id": c["building_node_id"],
                "building_name": graph.get_node_name(c["building_node_id"]),
                "floor": int(c.get("floor", 1)),
            }
            for c in cluster
        ],
    }


def extract_daily_gaps(
    slots: list[dict],
    graph: CampusGraph,
    default_dorm_node: str,
) -> list[dict]:
    """按星期分别进行忙碌区间合并，再自动识别 10-75 分钟的黄金碎片空档"""
    if not slots:
        return []
    by_day: dict[int, list[dict]] = {}
    for s in slots:
        by_day.setdefault(int(s.get("weekday", 1)), []).append(s)

    day_names = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    gaps: list[dict] = []

    for wd in sorted(by_day.keys()):
        ordered = _merge_busy_intervals(by_day[wd])
        for idx in range(len(ordered) - 1):
            cur = ordered[idx]
            nxt = ordered[idx + 1]
            t_start = hhmm_to_minutes(cur["end_time"])
            t_end = hhmm_to_minutes(nxt["start_time"])
            gap_min = t_end - t_start
            prefix = f"{day_names[wd]} " if len(by_day) > 1 else ""
            if 10 <= gap_min <= 75:
                energy = "RECOVERY" if cur.get("course_intensity") == "HIGH" and gap_min <= 25 else "ERRAND"
                gaps.append(
                    {
                        "gap_id": f"gap_{wd}_{idx+1}",
                        "label": f"{prefix}{cur['course_name']}下课 → {nxt['course_name']}",
                        "start_time": cur["end_time"],
                        "end_time": nxt["start_time"],
                        "gap_minutes": gap_min,
                        "start_node_id": cur["building_node_id"],
                        "start_node_name": graph.get_node_name(cur["building_node_id"]),
                        "start_floor": int(cur.get("floor", 1)),
                        "end_node_id": nxt["building_node_id"],
                        "end_node_name": graph.get_node_name(nxt["building_node_id"]),
                        "end_floor": int(nxt.get("floor", 1)),
                        "suggested_energy_mode": energy,
                    }
                )
            elif gap_min > 75:
                canteen_nodes = graph.list_pois_by_category("CANTEEN")
                target_node = canteen_nodes[0]["id"] if canteen_nodes else default_dorm_node
                end_str = f"{(t_start + 25) // 60:02d}:{(t_start + 25) % 60:02d}"
                gaps.append(
                    {
                        "gap_id": f"gap_meal_{wd}_{idx+1}",
                        "label": f"{prefix}{cur['course_name']}下课 → 饭前错峰空档",
                        "start_time": cur["end_time"],
                        "end_time": end_str,
                        "gap_minutes": 25,
                        "start_node_id": cur["building_node_id"],
                        "start_node_name": graph.get_node_name(cur["building_node_id"]),
                        "start_floor": int(cur.get("floor", 1)),
                        "end_node_id": target_node,
                        "end_node_name": graph.get_node_name(target_node),
                        "end_floor": 1,
                        "suggested_energy_mode": "ERRAND",
                    }
                )
    return gaps


def _match_bupt_building_and_floor(room_str: str, campus_code: str) -> tuple[str, int]:
    """从教室编号或地点文本中智能提取北邮楼宇 ID 与楼层（兼容 WakeUp 真实格式如 教学实验综合楼-N201、智慧教学楼-502、工程实验楼-123、s3 411）"""
    text = (room_str or "").strip().upper()
    floor = 1
    m_floor = re.search(r"[A-Z\- ](\d)\d{2}\b|\b(\d)\d{2}\b", text)
    if m_floor:
        digit = m_floor.group(1) or m_floor.group(2)
        floor = max(1, min(12, int(digit)))
    else:
        m_f = re.search(r"(\d{1,2})\s*[F层楼]", text)
        if m_f:
            floor = max(1, min(12, int(m_f.group(1))))

    if campus_code == "BENBU":
        if "未来" in text:
            return "BENBU_WEILAI", floor
        if "教三" in text or "J3" in text or text.startswith("3-"):
            return "BENBU_JIAO3", floor
        if "教四" in text or "J4" in text or text.startswith("4-"):
            return "BENBU_JIAO4", floor
        if "教二" in text or "J2" in text or text.startswith("2-"):
            return "BENBU_JIAO2", floor
        if "图书" in text:
            return "BENBU_LIBRARY", floor
        return "BENBU_JIAO3", floor

    if "公共教学" in text or "公教" in text:
        return "SHAHE_GONGJIAO", floor
    if "工程实验" in text or re.search(r"\bS3\b|实验楼\s*S3", text):
        return "SHAHE_GONGCHENG", floor
    if "雁西" in text:
        return "SHAHE_DORM_YANXI", floor
    if "智慧" in text or "ZH" in text:
        return "SHAHE_ZHIHUI", floor
    if "图书" in text:
        return "SHAHE_LIBRARY", floor
    if "N" in text and ("综合" in text or "教综" in text or re.search(r"-N\d|^N[- ]?\d", text)):
        return "SHAHE_JIAOZONG_N", floor
    if "S" in text and ("综合" in text or "教综" in text or re.search(r"-S\d|^S[- ]?\d", text)):
        return "SHAHE_JIAOZONG_S", floor
    return "SHAHE_JIAOZONG_S", floor


def parse_wakeup_ics(ics_text: str, campus_code: str = "SHAHE", ref_date: Optional[datetime] = None) -> list[dict]:
    """原生解析 WakeUp 课程表导出的 .ics 文件（自动识别星期、起止时间、楼宇楼层并过滤已结课课程）"""
    ref_date = ref_date or datetime.now()
    # 展开 RFC 5545 折行
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_text)
    events = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.DOTALL)

    active_slots: list[dict] = []
    all_slots: list[dict] = []
    seen_keys: set[tuple] = set()

    for block in events:
        # 去掉嵌套的 VALARM 块，避免误读其中的 DESCRIPTION
        clean_block = re.sub(r"BEGIN:VALARM.*?END:VALARM", "", block, flags=re.DOTALL)

        m_sum = re.search(r"^SUMMARY(?:;[^:]*)?:(.*)$", clean_block, flags=re.MULTILINE)
        m_start = re.search(r"^DTSTART(?:;[^:]*)?:(\d{8})T(\d{4})\d{2}", clean_block, flags=re.MULTILINE)
        m_end = re.search(r"^DTEND(?:;[^:]*)?:(\d{8})T(\d{4})\d{2}", clean_block, flags=re.MULTILINE)
        m_loc = re.search(r"^LOCATION(?:;[^:]*)?:(.*)$", clean_block, flags=re.MULTILINE)
        m_rrule = re.search(r"^RRULE:(.*)$", clean_block, flags=re.MULTILINE)

        if not (m_sum and m_start and m_end):
            continue

        course_name = m_sum.group(1).strip()
        start_date_str, start_hm = m_start.group(1), m_start.group(2)
        _, end_hm = m_end.group(1), m_end.group(2)

        dt_start = datetime.strptime(start_date_str, "%Y%m%d")
        weekday = dt_start.isoweekday()
        start_time = f"{start_hm[:2]}:{start_hm[2:]}"
        end_time = f"{end_hm[:2]}:{end_hm[2:]}"

        location_raw = m_loc.group(1).strip() if m_loc else ""
        b_id, fl = _match_bupt_building_and_floor(location_raw, campus_code)

        # 检查 RRULE 中的 UNTIL、未开课日期及单双周 INTERVAL 奇偶匹配
        is_active_this_week = True
        week_monday = ref_date.date() - timedelta(days=ref_date.isoweekday() - 1)
        this_week_day = week_monday + timedelta(days=weekday - 1)

        if dt_start.date() > this_week_day:
            is_active_this_week = False

        if m_rrule:
            rrule_str = m_rrule.group(1)
            m_until = re.search(r"UNTIL=(\d{8})", rrule_str)
            if m_until:
                until_dt = datetime.strptime(m_until.group(1), "%Y%m%d")
                if until_dt.date() < this_week_day:
                    is_active_this_week = False
            m_interval = re.search(r"INTERVAL=(\d+)", rrule_str)
            if m_interval and is_active_this_week:
                interval = max(1, int(m_interval.group(1)))
                weeks_diff = (this_week_day - dt_start.date()).days // 7
                if weeks_diff % interval != 0:
                    is_active_this_week = False
        else:
            # 无 RRULE 的一次性补课/调课：仅在其发生的当周有效，避免过期永久滞留
            if dt_start.date() != this_week_day:
                is_active_this_week = False

        slot = {
            "weekday": weekday,
            "course_name": course_name,
            "start_time": start_time,
            "end_time": end_time,
            "building_node_id": b_id,
            "floor": fl,
            "course_intensity": "HIGH" if any(k in course_name for k in ["高数", "线代", "物理", "数据结构", "算法", "概率", "离散", "数字逻辑", "系统基础", "程序设计"]) else "NORMAL",
        }
        all_slots.append(slot)
        if is_active_this_week:
            key = (weekday, start_time, end_time, course_name)
            if key not in seen_keys:
                seen_keys.add(key)
                active_slots.append(slot)

    # 若当前正好在寒暑假导致全部课程 UNTIL 都已过期，则兜底保留去重后的全部课程
    return active_slots if active_slots else all_slots


def parse_schedule_text(raw_text: str, campus_code: str = "SHAHE") -> list[dict]:
    """支持 WakeUp 导出 .ics 日历文件、JSON 或逐行中文课表（例：周一 08:00-09:45 高等数学 教综S-402）解析"""
    text = raw_text.strip()
    if "BEGIN:VCALENDAR" in text or "BEGIN:VEVENT" in text:
        return parse_wakeup_ics(text, campus_code)
    slots: list[dict] = []

    # 1. 尝试 JSON 格式（兼容 WakeUp 导出数组或自定义 JSON）
    if text.startswith("[") or text.startswith("{"):
        try:
            obj = json.loads(text)
            items = obj if isinstance(obj, list) else obj.get("courses") or obj.get("slots") or []
            for it in items:
                room = str(it.get("room") or it.get("location") or it.get("building_node_id") or "")
                b_id, fl = _match_bupt_building_and_floor(room, campus_code)
                cname = str(it.get("course_name") or it.get("name") or "课程")
                slots.append(
                    {
                        "weekday": max(1, min(7, int(it.get("weekday") or it.get("day") or 1))),
                        "course_name": cname,
                        "start_time": str(it.get("start_time") or "08:00"),
                        "end_time": str(it.get("end_time") or "09:45"),
                        "building_node_id": b_id,
                        "floor": int(it.get("floor") or fl),
                        "course_intensity": "HIGH" if any(k in cname for k in ["高数", "线代", "物理", "数据结构", "算法", "概率", "离散"]) else "NORMAL",
                    }
                )
            if slots:
                return slots
        except Exception:
            pass

    # 2. 逐行中文课表文本解析
    day_map = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7}
    line_pat = re.compile(
        r"(?:周|星期)?([一二三四五六日天1-7])\s+(\d{1,2}:\d{2})\s*[-~至到]\s*(\d{1,2}:\d{2})\s+(\S+)(?:\s+(.+))?"
    )
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = line_pat.search(line)
        if not m:
            continue
        wd = day_map.get(m.group(1), 1)
        st, et = m.group(2).zfill(5), m.group(3).zfill(5)
        cname = m.group(4)
        room = (m.group(5) or "").strip()
        b_id, fl = _match_bupt_building_and_floor(room, campus_code)
        slots.append(
            {
                "weekday": wd,
                "course_name": cname,
                "start_time": st,
                "end_time": et,
                "building_node_id": b_id,
                "floor": fl,
                "course_intensity": "HIGH" if any(k in cname for k in ["高数", "线代", "物理", "数据结构", "算法", "概率", "离散"]) else "NORMAL",
            }
        )
    return slots


def detect_live_gap_status(
    all_slots: list[dict],
    graph: CampusGraph,
    default_dorm_node: str,
    now_dt: Optional[datetime] = None,
) -> dict:
    """自动识别此刻处于：真实课间空档(IN_GAP) / 即将下课预告(UPCOMING_GAP) / 自由碎片模式(FREE_TIME)"""
    now_dt = now_dt or datetime.now()
    today_wd = now_dt.isoweekday()
    now_min = now_dt.hour * 60 + now_dt.minute

    today_slots = [s for s in all_slots if int(s.get("weekday", 1)) == today_wd]
    today_gaps = extract_daily_gaps(today_slots, graph, default_dorm_node)

    # 1. 检查是否正处于今日某个碎片空档中
    for g in today_gaps:
        s_min = hhmm_to_minutes(g["start_time"])
        e_min = hhmm_to_minutes(g["end_time"])
        if s_min <= now_min < e_min - 5:
            remain = e_min - now_min
            live_gap = dict(g)
            live_gap["gap_minutes"] = remain
            return {
                "mode": "IN_GAP",
                "headline": f"🔔 实时课间空档 · 距下节课还有 {remain} 分钟",
                "active_gap": live_gap,
            }

    # 2. 检查是否正在上课且距离下课 <= 10 分钟（即将下课预告态）
    for idx, slot in enumerate(sorted(today_slots, key=lambda x: hhmm_to_minutes(x["start_time"]))):
        s_min = hhmm_to_minutes(slot["start_time"])
        e_min = hhmm_to_minutes(slot["end_time"])
        if s_min <= now_min < e_min and (e_min - now_min) <= 10:
            matched = next((g for g in today_gaps if g["start_time"] == slot["end_time"]), None)
            if matched:
                return {
                    "mode": "UPCOMING_GAP",
                    "headline": f"⏳ 还有 {e_min - now_min} 分钟下课 · 提前规划顺路任务",
                    "active_gap": matched,
                }

    # 3. 非上课时间或周末：自由碎片时段模式，默认定位到用户设定的常驻位置（宿舍/图书馆）
    home_id = default_dorm_node or ("BENBU_DORM" if graph.campus_code == "BENBU" else "SHAHE_DORM_YANBEI")
    home_name = graph.get_node_name(home_id)
    return {
        "mode": "FREE_TIME",
        "headline": f"🌙 自由碎片模式 · 默认在{home_name}",
        "active_gap": {
            "gap_id": "free_home",
            "label": f"自由时段 · 从{home_name}出发",
            "start_time": now_dt.strftime("%H:%M"),
            "end_time": (now_dt + timedelta(minutes=25)).strftime("%H:%M"),
            "gap_minutes": 25,
            "start_node_id": home_id,
            "start_node_name": home_name,
            "start_floor": 1,
            "end_node_id": home_id,
            "end_node_name": home_name,
            "end_floor": 1,
            "suggested_energy_mode": "ERRAND",
        },
    }
