from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path = Path(os.getenv("OPS_AUTOMATION_DB", "ops_automation.sqlite3"))
    poll_interval_seconds: float = float(os.getenv("OPS_POLL_INTERVAL_SECONDS", "1.0"))
    max_retries: int = int(os.getenv("OPS_MAX_RETRIES", "2"))
    host: str = os.getenv("OPS_HOST", "127.0.0.1")
    port: int = int(os.getenv("OPS_PORT", "8000"))


settings = Settings()
