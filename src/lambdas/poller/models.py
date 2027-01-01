from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class Config:
    sessions_prefix: str
    webhook_param: str
    table_name: str
    hist_ttl_days: int
    agy_timeout_s: int

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            sessions_prefix=os.getenv(
                "SESSIONS_PREFIX", "/agent-meter/sessions/agy"),
            webhook_param=os.getenv(
                "WEBHOOK_PARAM", "/agent-meter/webhooks/discord"),
            table_name=os.getenv("TABLE_NAME", "agent-meter-quotas"),
            hist_ttl_days=int(os.getenv("HIST_TTL_DAYS", "30")),
            agy_timeout_s=int(os.getenv("AGY_TIMEOUT_S", "60")),
        )


@dataclass(frozen=True)
class Bucket:
    id: str
    group: str
    window: str
    remaining_pct: float
    reset_time: str | None = None


@dataclass(frozen=True)
class AccountSession:
    slug: str
    param_name: str
    email: str
    tier: str | None
    token_raw: str


@dataclass(frozen=True)
class PollResult:
    ok: bool
    buckets: dict[str, Bucket] = field(default_factory=dict)
    error: str | None = None
    returncode: int = 0
    transient: bool = False
    rotated_token: str | None = None


@dataclass(frozen=True)
class Alert:
    kind: Literal["reset", "error", "recovered"]
    slug: str
    email: str
    tier: str
    timestamp: str
    error: str | None = None
    transient: bool = False
    resets: tuple[tuple[float, Bucket], ...] = ()
    buckets: dict[str, Bucket] = field(default_factory=dict)
