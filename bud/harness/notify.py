from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

type Action = Literal["now", "digest", "drop"]


@dataclass(frozen=True)
class Candidate:
    id: str
    item: str | None
    title: str
    summary: str
    urgency: str
    source: str
    # Why the owner already asked for exactly this notice. Non-empty sends it
    # now unless the owner's own limits (quiet hours, the daily cap) say wait.
    requested: str = ""


@dataclass(frozen=True)
class NotifyContext:
    hour: int
    recent: int
    feedback: tuple[str, ...] = ()
    quiet_start: int = 23
    quiet_end: int = 8
    limit: int = 5


def decide(candidate: Candidate, context: NotifyContext) -> tuple[Action, str] | None:
    if "never" in context.feedback:
        return "drop", "主人要求不再推送"
    if candidate.urgency == "urgent":
        return "now", "需尽快处理"
    if context.hour >= context.quiet_start or context.hour < context.quiet_end:
        return "digest", "免打扰时段"
    if context.recent >= context.limit:
        return "digest", "达到每日上限"
    return None


def morning(now: datetime, hour: int) -> float:
    at = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return (at if at > now else at + timedelta(days=1)).timestamp()
