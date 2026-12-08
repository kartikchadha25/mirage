"""Settings, read from the environment and an optional local .env file.

The .env file is parsed by hand so the project needs no extra dependency.
Secrets are never logged or returned by the API.
"""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        # Real environment variables win over the file.
        if key and value and key not in os.environ:
            os.environ[key] = value


@dataclass
class Settings:
    mode: str = "standin"
    zoominfo_client_id: str = ""
    zoominfo_client_secret: str = ""
    zoominfo_token_url: str = "https://api.zoominfo.com/gtm/oauth/v1/token"
    zoominfo_api_base: str = "https://api.zoominfo.com/gtm"
    anthropic_api_key: str = ""
    run_credit_budget: int = 9
    standin_gated_tools: List[str] = field(default_factory=list)

    @property
    def claude_enabled(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def live_ready(self) -> bool:
        return bool(self.zoominfo_client_id and self.zoominfo_client_secret)


def load_settings(env_file: Path = ROOT / ".env") -> Settings:
    _load_dotenv(env_file)
    gated = os.environ.get("STANDIN_GATED_TOOLS", "")
    return Settings(
        mode=os.environ.get("ZOOMINFO_MODE", "standin").strip().lower() or "standin",
        zoominfo_client_id=os.environ.get("ZOOMINFO_CLIENT_ID", "").strip().strip('"').strip(),
        zoominfo_client_secret=os.environ.get("ZOOMINFO_CLIENT_SECRET", "").strip().strip('"').strip(),
        zoominfo_token_url=os.environ.get("ZOOMINFO_TOKEN_URL", Settings.zoominfo_token_url),
        zoominfo_api_base=os.environ.get("ZOOMINFO_API_BASE", Settings.zoominfo_api_base),
        anthropic_api_key=(os.environ.get("AI_API_KEY", "") or os.environ.get("ANTHROPIC_API_KEY", "")).strip().strip('"').strip(),
        run_credit_budget=int(os.environ.get("RUN_CREDIT_BUDGET", "9") or 9),
        standin_gated_tools=[t.strip() for t in gated.split(",") if t.strip()],
    )


def load_json(name: str) -> Dict:
    return json.loads((CONFIG_DIR / name).read_text())
