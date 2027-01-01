#!/usr/bin/env python3
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone

import boto3

import agy
import notifier
from models import Alert, Bucket, Config
from store import QuotaStore

logger = logging.getLogger("agent-meter.poller")
if "LOG_LEVEL" in os.environ:
    logging.getLogger("agent-meter").setLevel(os.environ["LOG_LEVEL"].upper())

_SESSION: boto3.Session | None = None


class _AccountLogger(logging.LoggerAdapter):
    """Prefixes logs with [slug] and merges account context into extra fields."""

    def process(self, msg, kwargs):
        kwargs["extra"] = {**self.extra, **(kwargs.get("extra") or {})}
        return f"[{self.extra['slug']}] {msg}", kwargs


def detect_resets(prev_buckets: dict[str, Bucket], cur_buckets: dict[str, Bucket]) -> list[tuple[float, Bucket]]:
    resets: list[tuple[float, Bucket]] = []
    for bid, cur in cur_buckets.items():
        prev = prev_buckets.get(bid)
        if prev is not None and prev.remaining_pct < 90 and cur.remaining_pct >= 95:
            resets.append((prev.remaining_pct, cur))
    return resets


def _resolve_tier(token_tier: str | None, prev_tier: str | None) -> str:
    if token_tier:
        return token_tier
    if prev_tier and prev_tier != "unknown":
        return prev_tier
    return "unknown"


def poll_all(session: boto3.Session, cfg: Config | None = None) -> dict:
    t0 = time.perf_counter()
    cfg = cfg or Config.from_env()
    store = QuotaStore(session, cfg.table_name, cfg.hist_ttl_days)
    agy_bin = agy.find_agy()

    webhook = store.load_webhook(cfg.webhook_param)
    sessions = store.load_sessions(cfg.sessions_prefix)
    logger.info(
        "Polling %d agy accounts into %s", len(sessions), cfg.table_name,
        extra={
            "event": "poll_started",
            "account_count": len(sessions),
            "table": cfg.table_name
        },
    )

    alerts: list[Alert] = []
    ok, errs = 0, 0
    for acc in sessions:
        t_acc = time.perf_counter()
        log = _AccountLogger(logger, {"slug": acc.slug, "account": acc.email})
        prev = store.get_latest(acc.email) or {}
        prev_buckets: dict[str, Bucket] = prev.get("buckets", {})
        tier = _resolve_tier(acc.tier, prev.get("tier"))

        t_agy = time.perf_counter()
        # Poll account usage via agy CLI
        result = agy.poll_usage(agy_bin, acc.token_raw, cfg.agy_timeout_s)
        if not result.ok and result.transient:
            log.warning("Transient agy failure (rc=%d). Retrying once...",
                        result.returncode, extra={"event": "account_retry"})
            result = agy.poll_usage(agy_bin, acc.token_raw, cfg.agy_timeout_s)
        # Time taken by polling an account usage
        agy_s = round(time.perf_counter() - t_agy, 3)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if result.rotated_token:
            store.save_token(acc.param_name, result.rotated_token)
            log.info("Persisted rotated OAuth token to SSM",
                     extra={"event": "token_rotated"})

        if not result.ok:
            errs += 1
            err = result.error or "unknown error"
            total_acc_s = round(time.perf_counter() - t_acc, 3)
            log.error(
                "agy usage failed (rc=%d, agy=%.2fs, total=%.2fs, transient=%s): %s",
                result.returncode, agy_s, total_acc_s, result.transient, err,
                extra={
                    "event": "account_error",
                    "returncode": result.returncode,
                    "transient": result.transient,
                    "error": err,
                    "agy_s": agy_s,
                    "duration_s": total_acc_s,
                },
            )
            store.save_error(acc, tier, prev_buckets, err, now)
            # Only error out if it is the first error after a success
            if prev.get("status") != "ERROR":
                alerts.append(Alert(
                    kind="error",
                    slug=acc.slug,
                    email=acc.email,
                    tier=tier,
                    timestamp=now,
                    error=err,
                    transient=result.transient,
                ))
            continue

        resets = detect_resets(prev_buckets, result.buckets)
        for old_pct, b in resets:
            log.info(
                "Quota reset detected on %s: %g%% -> %g%%", b.id, old_pct, b.remaining_pct,
                extra={"event": "quota_reset", "bucket_id": b.id,
                       "old_pct": old_pct, "new_pct": b.remaining_pct},
            )

        if resets:
            alerts.append(Alert(
                kind="reset", slug=acc.slug, email=acc.email, tier=tier, timestamp=now, resets=tuple(resets),
            ))
        elif prev.get("status") == "ERROR":
            alerts.append(Alert(
                kind="recovered", slug=acc.slug, email=acc.email, tier=tier, timestamp=now, buckets=result.buckets,
            ))

        store.save_ok(acc, tier, result.buckets, now)
        ok += 1
        total_acc_s = round(time.perf_counter() - t_acc, 3)
        log.info(
            "Polled account successfully (agy=%.2fs, total=%.2fs, buckets=%d)", agy_s, total_acc_s, len(
                result.buckets),
            extra={
                "event": "account_polled",
                "status": "OK",
                "bucket_count": len(result.buckets),
                "agy_s": agy_s,
                "duration_s": total_acc_s,
            },
        )

    notifier.send_discord(webhook, alerts)

    total_s = round(time.perf_counter() - t0, 3)
    logger.info(
        "Poll run completed (ok=%d, errors=%d, alerts=%d, %.2fs)", ok, errs, len(
            alerts), total_s,
        extra={"event": "poll_completed", "ok": ok, "errors": errs,
               "alerts": len(alerts), "total_s": total_s},
    )
    return {"ok": ok, "errors": errs, "alerts": len(alerts)}


def lambda_handler(event, context):
    global _SESSION
    if _SESSION is None:
        _SESSION = boto3.Session()
    return poll_all(_SESSION)


if __name__ == "__main__":
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    poll_all(boto3.Session(
        profile_name=os.getenv("AWS_PROFILE"),
        region_name=os.getenv("AWS_REGION"),
    ))
