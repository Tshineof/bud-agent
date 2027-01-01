import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self
from urllib.parse import urlsplit

from bud.harness.usage import Rates
from bud.model.openai import is_openai


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing {name}")
    return value


def _amount(key: str, default: float) -> float:
    amount = float(os.getenv(key, default))
    if not math.isfinite(amount) or amount < 0:
        raise ValueError(f"Invalid {key}")
    return amount


@dataclass(frozen=True)
class Config:
    data_dir: Path
    host: str
    port: int
    token_sha256: str = field(repr=False)
    base_url: str
    model: str
    api_key: str = field(repr=False)
    web_dir: Path | None = None

    daily_usd: float | None = None
    rates: Rates = field(default_factory=Rates)
    mcp: list[dict[str, Any]] = field(default_factory=list, repr=False)
    sandbox: bool = False
    max_tokens: int = 4096
    main_bot: str = "bud"
    computer: bool = False
    vision: bool = False
    openai: "OpenAI | None" = field(default=None, repr=False)
    link: "Link | None" = None
    desktop_socket: Path | None = None
    additional_digest: str | None = field(default=None, repr=False)
    web_search: bool = False

    def rates_for(self, model: str) -> Rates:
        if self.openai and is_openai(model):
            return self.openai.rates
        return self.rates

    @classmethod
    def from_env(cls) -> Self:
        digest = _required("BUD_TOKEN_SHA256").lower()
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid BUD_TOKEN_SHA256")
        additional = os.getenv("BUD_ADDITIONAL_TOKEN_SHA256") or None
        if additional and not re.fullmatch("[0-9a-f]{64}", additional):
            raise ValueError("Invalid BUD_ADDITIONAL_TOKEN_SHA256")
        port = int(_required("BUD_PORT"))
        if not 0 <= port <= 65535:
            raise ValueError("Invalid BUD_PORT")
        web_dir = os.getenv("BUD_WEB_DIR")
        return cls(
            Path(_required("BUD_DATA_DIR")),
            _required("BUD_HOST"),
            port,
            digest,
            _required("BUD_MODEL_BASE_URL"),
            _required("BUD_MODEL"),
            _required("BUD_MODEL_API_KEY"),
            Path(web_dir) if web_dir else None,
            _amount("BUD_DAILY_USD", 0) if "BUD_DAILY_USD" in os.environ else None,
            Rates(
                _amount("BUD_INPUT_USD_PER_M", Rates.input),
                _amount("BUD_CACHED_USD_PER_M", Rates.cached),
                _amount("BUD_OUTPUT_USD_PER_M", Rates.output),
            ),
            json.loads(os.getenv("BUD_MCP_SERVERS", "[]")),
            os.getenv("BUD_SANDBOX") == "1",
            int(os.getenv("BUD_MAX_TOKENS", "4096")),
            os.getenv("BUD_MAIN_BOT", "bud"),
            os.getenv("BUD_COMPUTER") == "1",
            os.getenv("BUD_MODEL_VISION") == "1",
            OpenAI.from_env(),
            Link.from_env(Path(_required("BUD_DATA_DIR"))),
            Path(sock) if (sock := os.getenv("BUD_DESKTOP_SOCKET")) else None,
            additional,
            os.getenv("BUD_WEB_SEARCH") == "1",
        )


@dataclass(frozen=True)
class Link:
    """The encrypted link to the owner's computers: the relay bud dials, the address
    pairing URIs give the Mac, and the file holding bud's link key (0600)."""

    relay: str
    public: str
    key: Path

    @classmethod
    def from_env(cls, data_dir: Path) -> "Link | None":
        relay = os.getenv("BUD_LINK_RELAY", "").strip()
        if not relay:
            return None
        # The Mac may reach the relay by another address than bud does, e.g. bud on
        # the relay's loopback and the Mac through the public port.
        public = os.getenv("BUD_LINK_PUBLIC", "").strip() or relay
        for name, url in (("BUD_LINK_RELAY", relay), ("BUD_LINK_PUBLIC", public)):
            if urlsplit(url).scheme not in ("ws", "wss"):
                raise ValueError(f"Invalid {name}")
        return cls(relay, public, data_dir / "link.json")


@dataclass(frozen=True)
class OpenAI:
    """A second provider, for bots whose model starts with gpt-."""

    api_key: str = field(repr=False)
    model: str = "gpt-6.3-astra"
    base_url: str = "https://api.openai.com/v1"
    effort: str = "low"
    proxy: str | None = field(default=None, repr=False)
    # Standard-tier list prices for gpt-6.3-astra, USD per million tokens.
    rates: Rates = field(default_factory=lambda: Rates(8.0, 0.40, 40.0))

    @classmethod
    def from_env(cls) -> "OpenAI | None":
        key = os.getenv("BUD_OPENAI_API_KEY", "").strip()
        if not key and (path := os.getenv("BUD_OPENAI_KEY_FILE")):
            key = Path(path).read_text().strip()
        if not key:
            return None
        effort = os.getenv("BUD_OPENAI_EFFORT", "low")
        if effort not in {"none", "minimal", "low", "medium", "high", "xhigh"}:
            raise ValueError("Invalid BUD_OPENAI_EFFORT")
        default = cls(key)
        model = os.getenv("BUD_OPENAI_MODEL", default.model)
        if not is_openai(model):
            raise ValueError("Invalid BUD_OPENAI_MODEL")
        return cls(
            key,
            model,
            os.getenv("BUD_OPENAI_BASE_URL", default.base_url),
            effort,
            os.getenv("BUD_OPENAI_PROXY") or None,
            Rates(
                _amount("BUD_OPENAI_INPUT_USD_PER_M", default.rates.input),
                _amount("BUD_OPENAI_CACHED_USD_PER_M", default.rates.cached),
                _amount("BUD_OPENAI_OUTPUT_USD_PER_M", default.rates.output),
            ),
        )
