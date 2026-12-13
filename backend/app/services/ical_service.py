"""RFC 5545 标准动态 .ics 日历订阅流生成器（实现系统级锁屏/灵动岛课间提醒唤起）"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..config import MINIPROGRAM_LAUNCH_URL


def build_ics_calendar(
    user_nickname: str,
    campus_name: str,
    gaps: list[dict],
    base_date: datetime | None = None,
) -> str:
    """为当日及未来 3 天的黄金碎片空档生成带提前 2 分钟弹窗提醒的 .ics 内容"""
    base_date = base_date or datetime.now()
    dtstamp = base_date.strftime("%Y%m%dT%H%M%S")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//BUPT YouWang//Campus Time-Gap Recommender//CN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:邮往直前 · 课间空档提醒({campus_name})",
        "X-WR-TIMEZONE:Asia/Shanghai",
    ]

    for day_offset in range(0, 3):
        day = base_date + timedelta(days=day_offset)
        day_str = day.strftime("%Y%m%d")
        for g in gaps:
            sh, sm = g["start_time"].split(":")
            eh, em = g["end_time"].split(":")
            dtstart = f"{day_str}T{int(sh):02d}{int(sm):02d}00"
            dtend = f"{day_str}T{int(eh):02d}{int(em):02d}00"
            uid = f"youwang-{day_str}-{g['gap_id']}@bupt.edu.cn"
            summary = f"[邮往直前] {g['gap_minutes']}分钟空档 · {g['start_node_name']}→{g['end_node_name']}"
            desc = (
                f"亲爱的{user_nickname}，即将进入{g['gap_minutes']}分钟碎片空档（{g['label']}）。\\n"
                f"点击下方链接一键查看顺路推荐卡片并开启防迟到倒计时：\\n"
                f"{MINIPROGRAM_LAUNCH_URL}"
            )
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{uid}",
                    f"DTSTAMP:{dtstamp}",
                    f"DTSTART;TZID=Asia/Shanghai:{dtstart}",
                    f"DTEND;TZID=Asia/Shanghai:{dtend}",
                    f"SUMMARY:{summary}",
                    f"DESCRIPTION:{desc}",
                    f"LOCATION:{g['start_node_name']}",
                    "BEGIN:VALARM",
                    "TRIGGER:-PT2M",
                    "ACTION:DISPLAY",
                    f"DESCRIPTION:还有2分钟下课！点开【邮往直前】看看顺路能办什么事",
                    "END:VALARM",
                    "END:VEVENT",
                ]
            )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
