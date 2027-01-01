"""Independent timers and watches: what the model sees, and what reaches the owner."""

from datetime import datetime
from pathlib import Path
from typing import Any

from bud.app import items
from bud.app.commands import setup
from bud.app.timers import Timers, fire_due, next_due
from bud.app.watches import Watches
from bud.harness.executor import Registry
from bud.harness.memory import Memory
from bud.runtime.runtime import Run, Runtime
from bud.runtime.store import SQLiteStore
from evals.clock import Clock
from tests.fake import FakeModel
from tests.test_notify import service
from tests.test_runtime import FlakyAgent
from tests.test_watches import Reader

START = datetime.fromisoformat("2026-11-17T10:00+08:00").timestamp()


async def arrange(
    store: SQLiteStore, request: str, *calls: tuple[str, dict[str, Any]]
) -> Run:
    """Run the calls in the owner's main thread, as an approved reply would."""
    runtime = Runtime(store, FlakyAgent(0), Registry(Timers(), Watches(Reader())))
    queued, _ = await runtime.submit("s", "main", request, "set it up")
    turn = await store.start_run(queued.id)
    assert turn
    run = Run(runtime, turn, await store.thread_events("s", "main"))
    if calls:
        await run.reply(
            [
                {"type": "tool_use", "id": str(i), "name": name, "input": args}
                for i, (name, args) in enumerate(calls)
            ]
        )
        await run.settle()
    return run


async def test_main_thread_sees_what_each_arrangement_covers(tmp_path: Path) -> None:
    async with SQLiteStore(tmp_path, Clock(START)) as store:
        await setup(store)
        run = await arrange(store, "empty")
        # Nothing standing: no context, so a clean Turn stays clean.
        assert await items.context(store, run.turn) == ""
        await run.reply([{"type": "text", "text": "nothing set"}])
        run = await arrange(
            store,
            "set",
            ("watch_add", {"kind": "page", "url": "https://a.test", "prompt": "开馆"}),
            ("follow_up", {"note": "复盘这周", "deadline": "2026-11-22T21:00+08:00"}),
        )
        text = await items.context(store, run.turn)
    assert "1 timers, 1 watches" in text
    assert '"purpose": "开馆"' in text and '"url": "https://a.test"' in text
    assert '"note": "复盘这周"' in text
    assert '"next": "2026-11-22T21:00:00+08:00", "repeats": null' in text


async def test_a_one_time_reminder_reaches_the_owner_without_the_judge(
    tmp_path: Path,
) -> None:
    clock = Clock(START)
    # The judge would hold both back. Only the routine is left to it.
    judge = FakeModel(
        '{"decision":"drop","reason":"nothing to review"}',
    )
    async with SQLiteStore(tmp_path, clock) as store:
        await setup(store)
        await Memory(store).setup()
        run = await arrange(
            store,
            "set",
            ("follow_up", {"note": "复盘这周", "deadline": "2026-11-22T21:00+08:00"}),
            ("schedule", {"note": "周报", "cron": "0 21 * * 0"}),
        )
        await run.reply([{"type": "text", "text": "set"}])
        clock.advance_to(datetime.fromisoformat("2026-11-22T21:00+08:00").timestamp())
        assert await fire_due(store) == 2
        for turn in (await store.snapshot("s")).turns:
            started = await store.start_run(turn.id)
            assert started
            run = Run(Runtime(store, FlakyAgent(0)), started, [])
            await run.reply([{"type": "text", "text": "本周没有可复盘的事项。"}])
        await service(store, judge).process()
        decided = [
            e.data
            for e in await store.events_after("s", 0)
            if e.type == "notify.decided"
        ]
    by_source = {d["source"]: (d["decision"], d["reason"]) for d in decided}
    assert sorted(by_source.values()) == [
        ("drop", "nothing to review"),
        ("now", "主人设定的一次性提醒"),
    ]
    assert len(judge.calls) == 1


async def test_a_routine_runs_on_the_owner_clock(tmp_path: Path) -> None:
    async with SQLiteStore(tmp_path, Clock(START)) as store:
        await setup(store)
        await arrange(
            store, "set", ("schedule", {"note": "周报", "cron": "0 21 * * 0"})
        )
        events = await store.events_after("s", 0)
    armed = next(e.data for e in events if e.type == "timer.armed")
    sunday = datetime.fromisoformat("2026-11-22T21:00+08:00").timestamp()
    assert armed["schedule"] == "CRON_TZ=Asia/Singapore 0 21 * * 0"
    assert armed["due_at"] == sunday
    said = next(e.data for e in events if e.type == "tool.result")
    assert "2026-11-22T21:00:00+08:00" in str(said)
    # A schedule stored before zones were named is read in UTC, as it was written.
    assert next_due("0 13 * * 0", START) == sunday
