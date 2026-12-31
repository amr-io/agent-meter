from __future__ import annotations

import json
import logging
import time
from decimal import Decimal

import boto3

from models import AccountSession, Bucket

logger = logging.getLogger("agent-meter.store")


def _serialize_buckets(buckets: dict[str, Bucket]) -> dict:
    return {
        bid: {
            "group": b.group,
            "window": b.window,
            "remaining_pct": Decimal(str(b.remaining_pct)),
            "reset_time": b.reset_time,
        }
        for bid, b in buckets.items()
    }


def _deserialize_buckets(raw: dict | None) -> dict[str, Bucket]:
    if not raw:
        return {}
    return {
        bid: Bucket(
            id=bid,
            group=v["group"],
            window=v["window"],
            remaining_pct=float(v["remaining_pct"]),
            reset_time=v.get("reset_time"),
        )
        for bid, v in raw.items()
    }


class QuotaStore:
    def __init__(self, session: boto3.Session, table_name: str, hist_ttl_days: int = 30) -> None:
        self._ssm = session.client("ssm")
        self._table = session.resource("dynamodb").Table(table_name)
        self._hist_ttl_days = hist_ttl_days

    def load_webhook(self, param_name: str) -> str:
        if not param_name:
            return ""
        try:
            return self._ssm.get_parameter(Name=param_name, WithDecryption=True)["Parameter"]["Value"]
        except Exception as e:
            logger.warning(
                "Could not read webhook parameter %s: %s", param_name, e,
                extra={"event": "webhook_param_missing", "param": param_name},
            )
            return ""

    def load_sessions(self, prefix: str) -> list[AccountSession]:
        sessions: list[AccountSession] = []
        paginator = self._ssm.get_paginator("get_parameters_by_path")
        for page in paginator.paginate(Path=prefix, WithDecryption=True):
            for p in page["Parameters"]:
                meta = json.loads(p["Value"])
                sessions.append(AccountSession(
                    slug=p["Name"].rsplit("/", 1)[-1],
                    param_name=p["Name"],
                    email=meta["id_token_email"].lower(),
                    tier=meta.get("tier_display_name"),
                    token_raw=p["Value"],
                ))
        return sessions

    def save_token(self, param_name: str, token_raw: str) -> None:
        self._ssm.put_parameter(
            Name=param_name, Value=token_raw, Type="SecureString", Overwrite=True)

    def get_latest(self, email: str) -> dict | None:
        item = self._table.get_item(
            Key={"pk": "LATEST", "sk": f"agy#{email}"}).get("Item")
        if not item:
            return None
        return {
            "status": item.get("status"),
            "tier": item.get("tier"),
            "buckets": _deserialize_buckets(item.get("buckets")),
        }

    def save_ok(self, acc: AccountSession, tier: str, buckets: dict[str, Bucket], polled_at: str) -> None:
        sk = f"agy#{acc.email}"
        serialized = _serialize_buckets(buckets)
        self._table.put_item(Item={
            "pk": "LATEST",
            "sk": sk,
            "slug": acc.slug,
            "account": acc.email,
            "tier": tier,
            "status": "OK",
            "polled_at": polled_at,
            "buckets": serialized,
            "error": None,
        })
        self._table.put_item(Item={
            "pk": f"HIST#{sk}",
            "sk": polled_at,
            "slug": acc.slug,
            "account": acc.email,
            "tier": tier,
            "polled_at": polled_at,
            "buckets": serialized,
            "expires_at": int(time.time()) + self._hist_ttl_days * 86400,
        })

    def save_error(
        self,
        acc: AccountSession,
        tier: str,
        prev_buckets: dict[str, Bucket],
        error: str,
        polled_at: str,
    ) -> None:
        self._table.put_item(Item={
            "pk": "LATEST",
            "sk": f"agy#{acc.email}",
            "slug": acc.slug,
            "account": acc.email,
            "tier": tier,
            "status": "ERROR",
            "polled_at": polled_at,
            "buckets": _serialize_buckets(prev_buckets),
            "error": error,
        })
