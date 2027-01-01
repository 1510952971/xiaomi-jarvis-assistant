import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from .models import LOCAL_TIME

DEFAULT_MEMORIES: list[tuple[str, Any, str]] = [
    ("home_city", "上海", "profile"),
    ("preferred_transit", "地铁", "travel"),
    ("station_buffer_minutes", 45, "travel"),
]

DEFAULT_RULES: list[tuple[str, str, str, str, int, str]] = [
    ("travel_ticket", "出行票务规划", "travel_ticket", "ASK_APPROVAL", 1, "识别车票/机票后生成多套出行方案等待确认"),
    ("parcel_pickup", "快递取件提醒", "parcel_pickup", "AUTO", 1, "自动记录取件码并安排提醒，无需弹窗打扰"),
    ("xiaoai_delegation", "超级小爱代操作", "xiaoai_delegation", "ASK_APPROVAL", 1, "调用超级小爱执行系统或生态操作前先请求确认"),
    ("bill_due", "账单缴费提醒", "bill_due", "AUTO", 1, "自动提取账单信息并加入提醒"),
    ("general_task", "通用任务规划", "general_task", "ASK_APPROVAL", 1, "其他任务默认生成备选方案后由用户选择"),
]


def now_iso() -> str:
    return datetime.now(LOCAL_TIME).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class Store:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memories (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    category TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    autonomy_level TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    description TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    event_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    autonomy_level TEXT NOT NULL,
                    context_json TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    chosen_option_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS scheduled_jobs (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    run_at TEXT NOT NULL,
                    job_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    fired_at TEXT
                );
                CREATE TABLE IF NOT EXISTS device_actions (
                    id TEXT PRIMARY KEY,
                    task_id TEXT,
                    action_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            ts = now_iso()
            for key, value, category in DEFAULT_MEMORIES:
                conn.execute(
                    "INSERT OR IGNORE INTO memories (key, value_json, category, updated_at) VALUES (?, ?, ?, ?)",
                    (key, json.dumps(value, ensure_ascii=False), category, ts),
                )
            for rid, name, event_type, level, enabled, desc in DEFAULT_RULES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO rules
                    (id, name, event_type, autonomy_level, enabled, description, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (rid, name, event_type, level, enabled, desc, ts),
                )

    def create_event(self, event_type: str, source: str, title: str, text: str) -> dict[str, Any]:
        eid = new_id("evt")
        ts = now_iso()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO events (id, type, source, title, text, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (eid, event_type, source, title, text, ts),
            )
        return {"id": eid, "type": event_type, "source": source, "title": title, "text": text, "created_at": ts}

    def list_memories(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value_json, category, updated_at FROM memories ORDER BY key").fetchall()
        return [
            {
                "key": r["key"],
                "value": json.loads(r["value_json"]),
                "category": r["category"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def get_memory_map(self) -> dict[str, Any]:
        return {m["key"]: m["value"] for m in self.list_memories()}

    def upsert_memory(self, key: str, value: Any, category: str = "preferences") -> dict[str, Any]:
        ts = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memories (key, value_json, category, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json=excluded.value_json,
                    category=excluded.category,
                    updated_at=excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), category, ts),
            )
        return {"key": key, "value": value, "category": category, "updated_at": ts}

    def delete_memory(self, key: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE key = ?", (key,))
            return cur.rowcount > 0

    def list_rules(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM rules ORDER BY id").fetchall()
        return [self._row_to_rule(r) for r in rows]

    def get_rule_by_event_type(self, event_type: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM rules WHERE event_type = ? LIMIT 1", (event_type,)).fetchone()
        return self._row_to_rule(row) if row else None

    def update_rule(self, rule_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {k: v for k, v in fields.items() if v is not None}
        if "enabled" in allowed:
            allowed["enabled"] = 1 if allowed["enabled"] else 0
        allowed["updated_at"] = now_iso()
        assignments = ", ".join(f"{k} = ?" for k in allowed)
        values = [*allowed.values(), rule_id]
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE rules SET {assignments} WHERE id = ?", values)
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM rules WHERE id = ?", (rule_id,)).fetchone()
        return self._row_to_rule(row) if row else None

    def create_task(
        self,
        event_id: str,
        title: str,
        event_type: str,
        status: str,
        autonomy_level: str,
        context: dict[str, Any],
        options: list[dict[str, Any]],
    ) -> dict[str, Any]:
        tid = new_id("tsk")
        ts = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks
                (id, event_id, title, event_type, status, autonomy_level, context_json, options_json, chosen_option_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                """,
                (
                    tid,
                    event_id,
                    title,
                    event_type,
                    status,
                    autonomy_level,
                    json.dumps(context, ensure_ascii=False),
                    json.dumps(options, ensure_ascii=False),
                    ts,
                    ts,
                ),
            )
        return self.get_task(tid)  # type: ignore[return-value]

    def list_tasks(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute("SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC", (status,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
        return [self._row_to_task(r) for r in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_task(row) if row else None

    def update_task_status(
        self, task_id: str, status: str, chosen_option_id: str | None = None
    ) -> dict[str, Any] | None:
        ts = now_iso()
        with self._connect() as conn:
            if chosen_option_id is not None:
                cur = conn.execute(
                    "UPDATE tasks SET status = ?, chosen_option_id = ?, updated_at = ? WHERE id = ?",
                    (status, chosen_option_id, ts, task_id),
                )
            else:
                cur = conn.execute(
                    "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                    (status, ts, task_id),
                )
            if cur.rowcount == 0:
                return None
        return self.get_task(task_id)

    def create_scheduled_job(self, task_id: str, run_at: str, job_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        jid = new_id("job")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO scheduled_jobs (id, task_id, run_at, job_type, payload_json, status, fired_at)
                VALUES (?, ?, ?, ?, ?, 'pending', NULL)
                """,
                (jid, task_id, run_at, job_type, json.dumps(payload, ensure_ascii=False)),
            )
        return {
            "id": jid,
            "task_id": task_id,
            "run_at": run_at,
            "job_type": job_type,
            "payload": payload,
            "status": "pending",
            "fired_at": None,
        }

    def list_scheduled_jobs(self, task_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if task_id:
            clauses.append("task_id = ?")
            params.append(task_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM scheduled_jobs {where} ORDER BY run_at ASC", params).fetchall()
        return [self._row_to_job(r) for r in rows]

    def mark_job_fired(self, job_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE scheduled_jobs SET status = 'fired', fired_at = ? WHERE id = ?",
                (now_iso(), job_id),
            )

    def cancel_task_jobs(self, task_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE scheduled_jobs SET status = 'cancelled' WHERE task_id = ? AND status = 'pending'",
                (task_id,),
            )

    def create_device_action(self, task_id: str | None, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        aid = new_id("act")
        ts = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO device_actions (id, task_id, action_type, payload_json, status, result_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'pending', NULL, ?, ?)
                """,
                (aid, task_id, action_type, json.dumps(payload, ensure_ascii=False), ts, ts),
            )
        return self.get_device_action(aid)  # type: ignore[return-value]

    def get_device_action(self, action_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM device_actions WHERE id = ?", (action_id,)).fetchone()
        return self._row_to_action(row) if row else None

    def list_device_actions(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM device_actions WHERE status = ? ORDER BY created_at ASC", (status,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM device_actions ORDER BY created_at DESC").fetchall()
        return [self._row_to_action(r) for r in rows]

    def update_device_action(self, action_id: str, status: str, result: Any = None) -> dict[str, Any] | None:
        ts = now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE device_actions SET status = ?, result_json = ?, updated_at = ? WHERE id = ?",
                (status, json.dumps(result, ensure_ascii=False) if result is not None else None, ts, action_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_device_action(action_id)

    @staticmethod
    def _row_to_rule(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "event_type": row["event_type"],
            "autonomy_level": row["autonomy_level"],
            "enabled": bool(row["enabled"]),
            "description": row["description"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "event_id": row["event_id"],
            "title": row["title"],
            "event_type": row["event_type"],
            "status": row["status"],
            "autonomy_level": row["autonomy_level"],
            "context": json.loads(row["context_json"]),
            "options": json.loads(row["options_json"]),
            "chosen_option_id": row["chosen_option_id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "task_id": row["task_id"],
            "run_at": row["run_at"],
            "job_type": row["job_type"],
            "payload": json.loads(row["payload_json"]),
            "status": row["status"],
            "fired_at": row["fired_at"],
        }

    @staticmethod
    def _row_to_action(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "task_id": row["task_id"],
            "action_type": row["action_type"],
            "payload": json.loads(row["payload_json"]),
            "status": row["status"],
            "result": json.loads(row["result_json"]) if row["result_json"] is not None else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
