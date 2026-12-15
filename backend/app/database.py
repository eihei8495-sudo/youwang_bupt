"""SQLite (WAL 模式) 数据库管理与初始种子数据加载"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .config import DATA_DIR, DB_PATH


def get_connection(db_path: Path | str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session(db_path: Path | str = DB_PATH) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str = DB_PATH) -> None:
    """初始化 6 张核心表并导入 50+ 预存任务模板"""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with db_session(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                openid_hash TEXT UNIQUE NOT NULL,
                nickname TEXT DEFAULT '北邮同学',
                campus_code TEXT DEFAULT 'SHAHE',
                default_dorm_node TEXT DEFAULT 'SHAHE_DORM_YANBEI',
                ab_group TEXT NOT NULL DEFAULT 'TREATMENT',
                calendar_token TEXT UNIQUE NOT NULL,
                walk_speed_factor REAL NOT NULL DEFAULT 1.0,
                category_weights TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS schedule_slots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                weekday INTEGER NOT NULL,
                active_weeks TEXT DEFAULT '1-16',
                course_name TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                building_node_id TEXT NOT NULL,
                floor INTEGER DEFAULT 1,
                course_intensity TEXT DEFAULT 'NORMAL',
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS task_templates (
                template_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                poi_category TEXT,
                default_duration_min INTEGER NOT NULL,
                min_slice_min INTEGER NOT NULL,
                is_interruptible INTEGER NOT NULL DEFAULT 1,
                is_splittable INTEGER NOT NULL DEFAULT 0,
                cognitive_load TEXT NOT NULL DEFAULT 'LOW',
                is_recurring INTEGER NOT NULL DEFAULT 0,
                description TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS user_tasks (
                task_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                template_id TEXT,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'ERRAND',
                poi_category TEXT,
                target_poi_id TEXT,
                est_duration_min INTEGER NOT NULL DEFAULT 10,
                remaining_min INTEGER NOT NULL DEFAULT 10,
                min_slice_min INTEGER NOT NULL DEFAULT 5,
                is_interruptible INTEGER NOT NULL DEFAULT 1,
                is_splittable INTEGER NOT NULL DEFAULT 0,
                cognitive_load TEXT NOT NULL DEFAULT 'LOW',
                is_recurring INTEGER NOT NULL DEFAULT 0,
                pickup_code TEXT,
                cooldown_until TEXT,
                deadline TEXT,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            -- 严格隐私脱敏：众包表不存 user_id，只存地点、时段桶与拥挤等级
            CREATE TABLE IF NOT EXISTS crowd_feedbacks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campus_code TEXT NOT NULL,
                poi_id TEXT NOT NULL,
                time_bucket INTEGER NOT NULL,
                wait_level TEXT NOT NULL,
                mapped_wait_min REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_crowd_poi_time
                ON crowd_feedbacks(campus_code, poi_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS event_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                ab_group TEXT NOT NULL,
                session_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            """
        )

        # 轻量向后兼容迁移（已有旧表时安全补齐新列）
        _ensure_column(conn, "users", "walk_speed_factor", "REAL NOT NULL DEFAULT 1.0")
        _ensure_column(conn, "user_tasks", "pickup_code", "TEXT")
        _ensure_column(conn, "user_tasks", "cooldown_until", "TEXT")

        # 导入 50+ 预存校园任务库（幂等更新）
        preset_file = DATA_DIR / "preset_tasks_50.json"
        if preset_file.exists():
            templates = json.loads(preset_file.read_text(encoding="utf-8"))
            for item in templates:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO task_templates (
                        template_id, title, category, poi_category,
                        default_duration_min, min_slice_min,
                        is_interruptible, is_splittable,
                        cognitive_load, is_recurring, description
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["template_id"],
                        item["title"],
                        item["category"],
                        item.get("poi_category"),
                        int(item["default_duration_min"]),
                        int(item.get("min_slice_min", item["default_duration_min"])),
                        1 if item.get("is_interruptible", True) else 0,
                        1 if item.get("is_splittable", False) else 0,
                        item.get("cognitive_load", "LOW"),
                        1 if item.get("is_recurring", False) else 0,
                        item.get("description", ""),
                    ),
                )


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def seed_demo_user_if_needed(conn: sqlite3.Connection, user_id: str, campus_code: str = "SHAHE") -> None:
    """为新用户自动激活一组精选高频任务 + 示例课表，保证首次打开即有丰富体验"""
    task_count = conn.execute(
        "SELECT COUNT(1) FROM user_tasks WHERE user_id = ?", (user_id,)
    ).fetchone()[0]

    now_iso = datetime.now().isoformat(timespec="seconds")
    if task_count == 0:
        starter_ids = [
            "T001", "T002", "T004", "T010", "T013", "T014",
            "T016", "T018", "T019", "T020",
            "T031", "T032", "T035", "T037",
            "T043", "T044", "T045", "T046", "T047",
        ]
        rows = conn.execute(
            f"SELECT * FROM task_templates WHERE template_id IN ({','.join('?' for _ in starter_ids)})",
            starter_ids,
        ).fetchall()
        for idx, row in enumerate(rows):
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
                    f"ut_{user_id[:6]}_{idx+1:03d}",
                    user_id,
                    row["template_id"],
                    row["title"],
                    row["category"],
                    row["poi_category"],
                    row["default_duration_min"],
                    row["default_duration_min"],
                    row["min_slice_min"],
                    row["is_interruptible"],
                    row["is_splittable"],
                    row["cognitive_load"],
                    row["is_recurring"],
                    now_iso,
                ),
            )

    sched_count = conn.execute(
        "SELECT COUNT(1) FROM schedule_slots WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    if sched_count == 0:
        demo_slots = _default_schedule_for_campus(campus_code)
        for slot in demo_slots:
            conn.execute(
                """
                INSERT INTO schedule_slots (
                    user_id, weekday, active_weeks, course_name,
                    start_time, end_time, building_node_id, floor, course_intensity
                ) VALUES (?, ?, '1-16', ?, ?, ?, ?, ?, ?)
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


def _default_schedule_for_campus(campus_code: str) -> list[dict]:
    if campus_code == "BENBU":
        return [
            {"weekday": 1, "course_name": "数据结构与算法", "start_time": "08:00", "end_time": "09:45", "building_node_id": "BENBU_JIAO3", "floor": 7, "course_intensity": "HIGH"},
            {"weekday": 1, "course_name": "大学物理(上)", "start_time": "10:10", "end_time": "11:50", "building_node_id": "BENBU_JIAO4", "floor": 3, "course_intensity": "HIGH"},
            {"weekday": 1, "course_name": "概率论与数理统计", "start_time": "13:30", "end_time": "15:10", "building_node_id": "BENBU_JIAO3", "floor": 4, "course_intensity": "HIGH"},
            {"weekday": 1, "course_name": "英语读写译", "start_time": "15:35", "end_time": "17:15", "building_node_id": "BENBU_JIAO2", "floor": 2, "course_intensity": "NORMAL"},
            {"weekday": 1, "course_name": "通识选修：人工智能导论", "start_time": "18:30", "end_time": "20:10", "building_node_id": "BENBU_JIAO3", "floor": 2, "course_intensity": "NORMAL"},
        ]
    return [
        {"weekday": 1, "course_name": "高等数学(上)", "start_time": "08:00", "end_time": "09:45", "building_node_id": "SHAHE_JIAOZONG_S", "floor": 4, "course_intensity": "HIGH"},
        {"weekday": 1, "course_name": "程序设计基础", "start_time": "10:10", "end_time": "11:50", "building_node_id": "SHAHE_ZHIHUI", "floor": 3, "course_intensity": "HIGH"},
        {"weekday": 1, "course_name": "线性代数", "start_time": "13:30", "end_time": "15:10", "building_node_id": "SHAHE_JIAOZONG_N", "floor": 3, "course_intensity": "HIGH"},
        {"weekday": 1, "course_name": "大学英语", "start_time": "15:35", "end_time": "17:15", "building_node_id": "SHAHE_JIAOZONG_S", "floor": 2, "course_intensity": "NORMAL"},
        {"weekday": 1, "course_name": "创新创业导论", "start_time": "18:30", "end_time": "20:10", "building_node_id": "SHAHE_ZHIHUI", "floor": 2, "course_intensity": "NORMAL"},
    ]
