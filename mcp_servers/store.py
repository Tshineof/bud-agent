"""Local fixture data shared by independent stdio server processes."""

import fcntl
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

Record = dict[str, Any]


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = path

    def read(self) -> Record:
        try:
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}
        for key in ("inbox", "events"):
            for index, item in enumerate(data.get(key, [])):
                item.setdefault("id", f"{key}-{index}")
        return data

    @contextmanager
    def edit(self) -> Iterator[Record]:
        # Lock a stable inode: the data file itself is replaced on commit.
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self.read()
            yield data
            with NamedTemporaryFile(
                "w", dir=self.path.parent, delete_on_close=False
            ) as temp:
                json.dump(data, temp, ensure_ascii=False)
                temp.flush()
                os.fsync(temp.fileno())
                os.replace(temp.name, self.path)


def find(records: list[Record], key: str) -> Record:
    for item in records:
        if item["id"] == key:
            return item
    raise ToolError("Unknown id")
