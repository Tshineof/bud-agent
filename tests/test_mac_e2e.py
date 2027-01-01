"""The real Mac program against bud's real computers, end to end: pairing over bud's HTTP
API, the hello checked against bud's own tool names, a tool call through the same
RemoteTools a bot uses, a drop in the middle of it, and both ways to revoke. Only the
relay is the loopback server, and the model is a fake that is never called."""

import asyncio
import hashlib
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest

from bud.app import delegation, items, timers
from bud.app.bots import Bots
from bud.app.commands import setup
from bud.app.computers import SESSION, Computers
from bud.app.config import Link
from bud.app.http import create_app
from bud.app.job_fit import JobFit
from bud.app.takeover import BrowserTools
from bud.app.watches import Watches
from bud.hands.remote import RemoteTools
from bud.hands.sandbox import Sandbox
from bud.hands.tools import Tools
from bud.harness.agent import ChatAgent
from bud.harness.executor import Registry
from bud.harness.memory import Memory
from bud.harness.memory_tools import MemoryTools
from bud.harness.policy import RULES
from bud.harness.skills import Skills
from bud.link.relay import Offline
from bud.link.server import Relay
from bud.runtime.runtime import Runtime
from bud.runtime.store import SQLiteStore
from bud.runtime.types import Replay, ToolCall, ToolOutcome
from computer.mac.codex import Setup
from computer.mac.program import TOOLS, Home, Program, Tool
from tests.fake import FakeModel
from tests.test_http import AUTH
from tests.test_link import FAST, running, until
from tests.test_runtime import Clock

SKILLS = Path(__file__).resolve().parent.parent / "bud" / "skills"


async def reserved(
    store: SQLiteStore, http: httpx.AsyncClient, workspace: Path
) -> frozenset[str]:
    """bud's own tool names, built as `registry()` in bud/app/main.py builds them, with
    every optional source switched on so the set is as large as it gets."""
    memory = Memory(store, "iris", share=True)
    await memory.setup()
    skills = Skills(SKILLS)
    await asyncio.to_thread(skills.load_index)
    sources = Registry(Tools(http, workspace))
    installed = Registry(
        sources,
        BrowserTools(store, "iris", []),
        Watches(sources, "iris"),
        delegation.Delegate(),
        MemoryTools(memory),
        JobFit(workspace),
        timers.Timers(),
        items.Items("iris"),
        skills,
        Sandbox(workspace),
    )
    return frozenset({*installed.providers, *RULES})


@dataclass
class Bud:
    store: SQLiteStore
    computers: Computers
    client: httpx.AsyncClient

    async def pair(self, request: str) -> str:
        reply = await self.client.post(
            "/api/computers/pairing", json={"request_id": request}
        )
        assert reply.status_code == 200
        return reply.json()["uri"]

    async def listed(self) -> list[dict[str, Any]]:
        return (await self.client.get("/api/computers")).json()["computers"]

    async def events(self, kind: str) -> list[dict[str, Any]]:
        return [
            e.data for e in await self.store.events_after(SESSION, 0) if e.type == kind
        ]


@asynccontextmanager
async def bud(tmp_path: Path, relay: Relay) -> AsyncIterator[Bud]:
    async with (
        SQLiteStore(tmp_path / "bud", Clock()) as store,
        httpx.AsyncClient(trust_env=False) as http,
    ):
        await setup(store)
        bots = Bots(store, "iris")
        await bots.setup("script", ["recall", "remember"])
        link = Link(relay.url, relay.url, tmp_path / "link.json")
        names = await reserved(store, http, tmp_path / "workspace")
        computers = Computers(store, link, names, retry=FAST)
        runtime = Runtime(store, ChatAgent(FakeModel()))
        await computers.setup(runtime)
        app = create_app(
            runtime,
            hashlib.sha256(b"test-only").hexdigest(),
            bots=bots,
            computers=computers,
        )
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers=AUTH,
            ) as client,
            running(computers.run()),
        ):
            yield Bud(store, computers, client)


class Mac:
    """The real program with the real noop definition; its run counts and can be held."""

    def __init__(self, folder: Path) -> None:
        self.home = Home(folder / "mac")
        self.home.prepare()
        # Without codex-acp, whatever this machine has installed.
        self.codex = Setup(None, folder / "codex.sock", folder / "Bud")
        self.statuses: list[str] = []
        self.runs = 0
        self.release = asyncio.Event()
        self.release.set()

    def program(self, serving: bool = False) -> Program:
        return Program(
            self.home,
            self.statuses.append if serving else lambda _: None,
            tools={"noop": Tool(TOOLS["noop"].definition, self._noop())},
            codex=self.codex,
            now=time.time,
            retry=FAST,
        )

    def _noop(self) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
        async def run(arguments: dict[str, Any]) -> dict[str, Any]:
            self.runs += 1
            await self.release.wait()
            return await TOOLS["noop"].run(arguments)

        return run


@pytest.fixture
async def relay(tmp_path: Path) -> AsyncIterator[Relay]:
    relay = Relay(devices=tmp_path / "devices.json")
    await relay.start()
    yield relay
    await relay.stop()


def call(id: str) -> ToolCall:
    return ToolCall(id, "turn-1", id, "noop", {}, Replay.SAFE)


OK = ToolOutcome("ok", False)


async def test_the_mac_pairs_serves_noop_survives_a_drop_and_bud_revokes_it(
    relay: Relay, tmp_path: Path
) -> None:
    mac = Mac(tmp_path)
    async with asyncio.timeout(30), bud(tmp_path, relay) as b:
        await mac.program().pair(await b.pair("pair"))
        async with running(mac.program(serving=True).run()) as [serving]:
            [paired] = await b.events("computer.paired")
            device = paired["id"]
            await until(lambda: b.computers.online(device))
            [listed] = await b.listed()
            assert listed | {"paired_at": 0} == {
                "id": device,
                "name": "Mac",
                "online": True,
                "paired_at": 0,
                "tools": ["noop"],
                "runners": [mac.codex.runner()],
            }
            [recorded] = await b.events("computer.manifest")
            remote = RemoteTools(b.computers.mac(device), recorded["manifest"]["tools"])

            assert await remote.start(call("exec-1")) == OK
            assert await remote.start(call("exec-1")) == OK
            assert await remote.query(call("exec-1")) == OK
            assert mac.runs == 1

            # The tunnel drops while the Mac is still running the call.
            mac.release.clear()
            first = asyncio.create_task(remote.start(call("exec-2")))
            await until(lambda: mac.runs == 2)
            await relay.stop()
            with pytest.raises(Offline):
                await first
            await relay.start()
            await until(lambda: b.computers.online(device))
            assert await remote.query(call("exec-2")) is None
            again = asyncio.create_task(remote.start(call("exec-2")))
            mac.release.set()
            assert await again == OK
            assert mac.runs == 2

            revoked = await b.client.request(
                "DELETE", f"/api/computers/{device}", json={"request_id": "revoke"}
            )
            assert revoked.json() == {"computer": device, "revoked": True}
            await serving
        assert mac.statuses[-1] == "revoked"
        assert mac.home.bud() is not None and mac.home.identity.exists()
        assert await b.listed() == []
        assert await b.events("computer.revoked") == [{"id": device, "by": "owner"}]


async def test_the_mac_revokes_itself_with_forget(relay: Relay, tmp_path: Path) -> None:
    mac = Mac(tmp_path)
    async with asyncio.timeout(20), bud(tmp_path, relay) as b:
        await mac.program().pair(await b.pair("pair"))
        [paired] = await b.events("computer.paired")
        device = paired["id"]
        async with running(mac.program(serving=True).run()):
            await until(lambda: b.computers.online(device))
        # The app stops `run` before it starts `forget`.
        assert await mac.program().forget()
        assert await b.events("computer.revoked") == [{"id": device, "by": "computer"}]
        assert await b.listed() == []
        assert mac.home.bud() is None and not mac.home.identity.exists()
