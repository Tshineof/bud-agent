from typing import Any

from bud.runtime.types import Fenced, Replay, ToolCall, ToolOutcome

from .memory import KINDS, Memory, credentials, current_run, owner_text, render
from .powers import Power

_TOOLS = {
    "remember": (
        "Save a durable memory and return its id. Never store passwords, codes or keys, nor a note that one was given. Tell the owner you did not and why.",
        ["kind", "text"],
        [Power.REMEMBER],
    ),
    "recall": (
        "Search active memories for relevant facts and their ids.",
        ["query"],
        [],
    ),
    "forget": ("Remove a memory by its id.", ["id"], []),
}


class MemoryTools:
    def __init__(self, memory: Memory) -> None:
        self.memory = memory
        self.definitions: list[dict[str, Any]] = []
        for name, (description, keys, powers) in _TOOLS.items():
            properties: dict[str, Any] = {key: {"type": "string"} for key in keys}
            if name == "remember":
                if memory.share:
                    properties["scope"] = {
                        "type": "string",
                        "enum": ["private", "shared"],
                    }
                properties["kind"]["enum"] = sorted(KINDS)
            self.definitions.append(
                {
                    "name": name,
                    "description": description,
                    "input_schema": {
                        "type": "object",
                        "properties": properties,
                        "required": keys,
                        "additionalProperties": False,
                    },
                    "powers": powers,
                }
            )

    def replay(self, name: str) -> Replay:
        return Replay.SAFE if name in _TOOLS else Replay.NEVER

    async def query(self, call: ToolCall) -> ToolOutcome | None:
        return None

    async def start(self, call: ToolCall) -> ToolOutcome:
        args = call.arguments
        if (
            call.name not in _TOOLS
            or (
                args.keys()
                - (
                    {"scope"}
                    if call.name == "remember" and self.memory.share
                    else set()
                )
            )
            != set(_TOOLS[call.name][1])
            or args.get("scope", "private") not in ("private", "shared")
            or not all(isinstance(x, str) and x.strip() for x in args.values())
        ):
            return ToolOutcome("Invalid memory tool or arguments", True)
        try:
            return await {
                "remember": self.remember,
                "recall": self.recall,
                "forget": self.forget,
            }[call.name](call)
        except Fenced:
            raise
        except KeyError:
            return ToolOutcome("Memory not found", True)
        except ValueError:
            return ToolOutcome("Invalid memory arguments", True)

    async def remember(self, call: ToolCall) -> ToolOutcome:
        a = call.arguments
        # The model can reword around a value, so look for what the owner stated.
        said = owner_text(current_run.get().history())
        if any(v in a["text"] for v in credentials(said + "\n" + a["text"])):
            return ToolOutcome(
                "Not saved. Memory never holds passwords, codes or keys. "
                "Say so plainly, without repeating the value.",
                True,
            )
        target = (
            Memory(self.memory.store, "shared")
            if a.get("scope") == "shared"
            else self.memory
        )
        return ToolOutcome(
            await target.remember(
                current_run.get(), call.execution_id, a["kind"], a["text"]
            )
        )

    async def recall(self, call: ToolCall) -> ToolOutcome:
        rows = await self.memory.recall(call.arguments["query"])
        await current_run.get().record(
            "memory.recalled",
            {
                "external": any(r["source"]["origin"] == "external" for r in rows),
                "execution_id": call.execution_id,
                "ids": [r["id"] for r in rows],
            },
        )
        return ToolOutcome(render(rows) if rows else "No matching memories")

    async def forget(self, call: ToolCall) -> ToolOutcome:
        await self.memory.forget(
            current_run.get(), call.execution_id, call.arguments["id"]
        )
        return ToolOutcome("Forgotten")
