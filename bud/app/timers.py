import math
import sqlite3
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from croniter import croniter

from bud.harness.fold import ZONE
from bud.harness.powers import Power
from bud.runtime.crash import crashpoint
from bud.runtime.events import append
from bud.runtime.store import SQLiteStore, enqueue
from bud.runtime.types import InvalidCommand, ToolCall, ToolOutcome, ToolWrite, Turn

from .commands import LocalTools, deadline, definition
from .items import current

SCHEMA = """CREATE TABLE IF NOT EXISTS timers(
id TEXT PRIMARY KEY, session TEXT NOT NULL, item TEXT, thread TEXT NOT NULL, due_at REAL NOT NULL,
schedule TEXT,input TEXT NOT NULL,status TEXT NOT NULL, created_at REAL NOT NULL)"""


_ZONED = "CRON_TZ="


def local(cron: str) -> str:
    """Pin a five-field cron the owner gave in their own clock to the owner's zone."""
    fields(cron)
    return f"{_ZONED}{ZONE.key} {cron}"


def fields(cron: str) -> str:
    if len(cron.split()) != 5 or any(c not in "0123456789 *,/-" for c in cron):
        raise ValueError("Expected a five-field cron expression")
    return cron


def next_due(cron: str, now: float) -> float:
    """The first moment after now that cron names, read in its CRON_TZ= zone, or in UTC without one."""
    zone, plain = UTC, cron
    if cron.startswith(_ZONED):
        name, _, plain = cron.removeprefix(_ZONED).partition(" ")
        zone = ZoneInfo(name)
    start = datetime.fromtimestamp(now, zone)
    return croniter(fields(plain), start).get_next(datetime).timestamp()


class Timers(LocalTools):
    @property
    def definitions(self) -> list[dict[str, Any]]:
        return [
            definition(
                "follow_up",
                "Remind the owner once at one moment, or wake the current item once. It never repeats. "
                "A day or time named without every/每 is one moment: 周五下午三点提醒我交表 fires once. "
                "For a clock time use deadline (ISO local time with offset) and weekday (Monday=1, Sunday=7); "
                "for a delay use in (seconds). Not for conditional mail.",
                {
                    "note": "string",
                    "in": "number",
                    "at": "number",
                    "deadline": "string",
                    "weekday": "integer",
                },
                "note",
                powers=[Power.LATER, Power.TELL_OWNER],
            ),
            definition(
                "schedule",
                "Create a routine that repeats on its own thread. cron is five fields in the owner's local time, "
                "the clock the owner speaks in: 0 21 * * 0 is every Sunday at 21:00. "
                "Only when the owner asks for repetition (every, daily, weekly, 每天, 每周, 每个月). "
                "A named day or time alone is one moment: use follow_up.",
                {"note": "string", "cron": "string"},
                "note",
                "cron",
                powers=[Power.LATER, Power.TELL_OWNER],
            ),
        ]

    async def start(self, call: ToolCall) -> ToolOutcome:
        def arm(db: sqlite3.Connection, turn: Turn) -> ToolOutcome:
            args = call.arguments
            now = turn.updated_at
            cron = None
            thread = turn.thread
            note = args.get("note")
            if not isinstance(note, str) or not note.strip():
                return ToolOutcome("Expected a note", True)
            try:
                if call.name == "schedule" and isinstance(args.get("cron"), str):
                    cron = local(args["cron"])
                    due = next_due(cron, now)
                elif call.name == "follow_up" and "deadline" in args:
                    if "at" in args or "in" in args:
                        raise ValueError
                    due = deadline(args, now)
                elif call.name == "follow_up" and ("in" in args) != ("at" in args):
                    stamp = args.get("in", args.get("at"))
                    if isinstance(stamp, bool) or not isinstance(stamp, int | float):
                        raise ValueError
                    due = now + stamp if "in" in args else stamp
                    if not math.isfinite(due) or due <= now:
                        raise ValueError
                else:
                    raise ValueError
            except InvalidCommand as exc:
                return ToolOutcome(str(exc) or "Expected a future time", True)
            except (ValueError, OverflowError):
                return ToolOutcome(
                    "Expected a future time or a five-field cron in local time", True
                )
            item = current(db, turn) if not cron else None
            if not item:
                thread = "routine-" + call.execution_id
            if item and item["state"].get("kind") == "reply":
                return ToolOutcome("Use revise_reply to change the deadline", True)
            if item and item["status"] != "open":
                return ToolOutcome("Item is not open", True)
            row = db.execute(
                """INSERT INTO timers(id,session,item,thread,due_at,schedule,input,status,created_at)
                VALUES(?,?,?,?,?,?,?,'armed',?) RETURNING *""",
                (
                    call.execution_id,
                    turn.session,
                    item["id"] if item else None,
                    thread,
                    due,
                    cron,
                    note,
                    now,
                ),
            ).fetchone()
            append(db, turn, "timer.armed", dict(row))
            when = datetime.fromtimestamp(due, ZONE).isoformat()
            return ToolOutcome(f"Timer {call.execution_id} due at {when}")

        return ToolWrite(write=arm)


async def fire_due(store: SQLiteStore) -> int:
    def fire(db: sqlite3.Connection) -> int:
        now = store.clock.now()
        rows = db.execute(
            "SELECT * FROM timers WHERE status='armed' AND due_at<=? AND (item IS NULL OR item IN (SELECT id FROM items WHERE status='open')) ORDER BY due_at,rowid",
            (now,),
        ).fetchall()
        for timer in rows:
            due = timer["due_at"]
            key = f"timer:{timer['id']}:{due}"
            late = now - due
            text = f"Timer due (late by {late:.0f} seconds): {timer['input']}"
            turn, _ = enqueue(
                db, timer["session"], timer["thread"], key, text, now, origin="timer"
            )
            following = next_due(timer["schedule"], now) if timer["schedule"] else None
            db.execute(
                "UPDATE timers SET status=?,due_at=coalesce(?,due_at) WHERE id=?",
                ("armed" if following else "fired", following, timer["id"]),
            )
            append(
                db,
                turn,
                "timer.fired",
                {
                    "id": timer["id"],
                    "item": timer["item"],
                    "due_at": due,
                    "late_by": late,
                    "next_due": following,
                },
            )
            crashpoint("timer.before_commit")
        return len(rows)

    count = await store.transaction(fire)
    if count:
        crashpoint("timer.committed")
    return count
