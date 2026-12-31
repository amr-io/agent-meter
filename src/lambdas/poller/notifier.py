from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import datetime

from models import Alert, Bucket

logger = logging.getLogger("agent-meter.notifier")

COLORS = {
    "reset": 3066993,      # green
    "recovered": 3447003,  # blue
    "warning": 15844367,   # amber
    "error": 15158332,     # red
}
MAX_EMBEDS_PER_POST = 10


def discord_ts(iso_str: str | None) -> str:
    if not iso_str:
        return "-"
    try:
        epoch = int(datetime.fromisoformat(
            iso_str.replace("Z", "+00:00")).timestamp())
        return f"<t:{epoch}:R>"
    except ValueError:
        return iso_str


def _bucket_summary_fields(buckets: dict[str, Bucket]) -> list[dict]:
    by_group: dict[str, list[str]] = {}
    for b in buckets.values():
        reset = f" ({discord_ts(b.reset_time)})" if b.reset_time else ""
        by_group.setdefault(b.group, []).append(
            f"{b.window}: **{b.remaining_pct:g}%**{reset}")
    return [{"name": group, "value": "\n".join(lines), "inline": True} for group, lines in by_group.items()]


def _failure_parts(alert: Alert, *, title: str, color: str, action: str) -> tuple[str, str, str, list[dict]]:
    return (
        title,
        color,
        f"```\n{alert.error or 'unknown error'}\n```",
        [
            {"name": "Account", "value": f"`{alert.email}`", "inline": True},
            {"name": "Tier", "value": alert.tier, "inline": True},
            {"name": "Action", "value": action, "inline": True},
        ],
    )


def _reset_parts(alert: Alert) -> tuple[str, str, str, list[dict]]:
    fields = [
        {
            "name": f"{b.group} ({b.window})",
            "value": f"{old_pct:g}% → **{b.remaining_pct:g}%**\nNext reset: {discord_ts(b.reset_time)}",
            "inline": True,
        }
        for old_pct, b in alert.resets
    ]
    return f"Quota Reset - {alert.slug}", "reset", f"`{alert.email}` • {alert.tier}", fields


def _recovered_parts(alert: Alert) -> tuple[str, str, str, list[dict]]:
    return (
        f"Account Recovered - {alert.slug}",
        "recovered",
        f"`{alert.email}` • {alert.tier} is polling normally again.",
        _bucket_summary_fields(alert.buckets),
    )


def build_embed(alert: Alert) -> dict:
    match alert:
        case Alert(kind="error", transient=True):
            title, color, description, fields = _failure_parts(
                alert,
                title=f"Poll Timed Out - {alert.slug}",
                color="warning",
                action="Transient network error - will retry next poll",
            )
        case Alert(kind="error"):
            title, color, description, fields = _failure_parts(
                alert,
                title=f"Poll Failed - {alert.slug}",
                color="error",
                action=f"`accounts.py update {alert.slug}`",
            )
        case Alert(kind="reset"):
            title, color, description, fields = _reset_parts(alert)
        case Alert(kind="recovered"):
            title, color, description, fields = _recovered_parts(alert)
        case _:
            raise ValueError(f"unsupported alert kind: {alert.kind}")

    return {
        "title": title,
        "description": description,
        "color": COLORS[color],
        "fields": fields,
        "timestamp": alert.timestamp,
        "footer": {"text": "agent-meter • agy"},
    }


def send_discord(webhook_url: str, alerts: list[Alert]) -> None:
    if not webhook_url or not alerts:
        return

    embeds = [build_embed(a) for a in alerts]
    for i in range(0, len(embeds), MAX_EMBEDS_PER_POST):
        batch = embeds[i: i + MAX_EMBEDS_PER_POST]
        payload = json.dumps(
            {"username": "agent-meter", "embeds": batch}).encode()
        req = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "agent-meter/1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                logger.info(
                    "Sent Discord webhook batch (%d embeds, status=%d)",
                    len(batch), resp.status,
                    extra={"event": "webhook_sent", "embed_count": len(
                        batch), "status_code": resp.status},
                )
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:300]
            logger.error(
                "Discord webhook failed with HTTP %d: %s",
                e.code, body,
                extra={"event": "webhook_failed",
                       "status_code": e.code, "error": body},
            )
        except Exception as e:
            logger.error(
                "Discord webhook request failed: %s", e,
                extra={"event": "webhook_failed", "error": str(e)},
            )
