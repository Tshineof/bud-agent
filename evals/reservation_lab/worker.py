"""The sacrificial process only executes an already-approved, durable call."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from bud.app.bots import Bots
from bud.app.takeover import BrowserTools
from bud.harness.agent import ChatAgent
from bud.harness.policy import Policy
from bud.runtime.runtime import Runtime
from bud.runtime.store import SQLiteStore
from evals.clock import Clock
from evals.computer import claim

from .planner import SYSTEM, Planner

SESSION = "practice"


@asynccontextmanager
async def worker(
    folder: Path, socket: Path, now: float, command: Path | None = None
) -> AsyncIterator[Runtime]:
    async with SQLiteStore(folder, Clock(now)) as store:
        desktop = BrowserTools(store, "bud", [], path=socket)
        names = ["browser_read", "browser_click"]
        await Bots(store, "bud").setup(Planner.model, names)
        tools = [tool for tool in desktop.definitions if tool["name"] in names]
        agent = ChatAgent(Planner(folder, command), tools, system=SYSTEM)
        yield Runtime(store, agent, desktop, Policy())


async def execute(folder: Path, socket: Path) -> None:
    async with worker(folder, socket, 2) as runtime:
        (turn,) = (await runtime.snapshot(SESSION)).turns
        run = await claim(runtime, turn.id)
        await run.settle()
        raise AssertionError("Expected browser.executed to kill this process")


if __name__ == "__main__":
    asyncio.run(execute(Path(sys.argv[1]), Path(sys.argv[2])))
