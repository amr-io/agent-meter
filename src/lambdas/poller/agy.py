from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from models import Bucket, PollResult

TOKEN_REL = Path(".gemini/antigravity-cli/antigravity-oauth-token-unified")
CLI_LOG_REL = Path(".gemini/antigravity-cli/cli.log")
SESSION_MARKERS = (
    # standard Linux (EC2 / Lambda container)
    Path(".gemini/antigravity-unified-session"),
    # WSL file-storage branch in agy
    Path(".gemini/antigravity-cli/antigravity-oauth-token-unified-session"),
)
TRANSIENT_LOG_PATTERNS = (
    "keyringAuth: timed out",
    "TLS handshake timeout",
    "i/o timeout",
)


def find_agy() -> str:
    return shutil.which("agy") or str(Path.home() / ".local/bin/agy")


def parse_usage(stdout: str) -> dict[str, Bucket]:
    groups = json.loads(stdout)["command"]["data"]["groups"]
    buckets: dict[str, Bucket] = {}
    for g in groups:
        for b in g["buckets"]:
            buckets[b["id"]] = Bucket(
                id=b["id"],
                group=g["name"],
                window=b["window"],
                remaining_pct=round(b["remaining_fraction"] * 100, 2),
                reset_time=b.get("reset_time"),
            )
    return buckets


def merge_rotated_token(old_raw: str, new_raw: str) -> str:
    """Preserves tier_display_name, which agy drops when refreshing an expired access token."""
    try:
        old_meta = json.loads(old_raw)
        new_meta = json.loads(new_raw)
        if old_meta.get("tier_display_name") and not new_meta.get("tier_display_name"):
            new_meta["tier_display_name"] = old_meta["tier_display_name"]
            return json.dumps(new_meta)
    except json.JSONDecodeError:
        pass
    return new_raw


def diagnose_failure(stderr: str, stdout: str, cli_log: str = "") -> tuple[str, bool]:
    """Detects transient OAuth/network timeouts hidden behind agy's generic sign-in error."""
    combined = f"{cli_log}\n{stderr}"
    for pattern in TRANSIENT_LOG_PATTERNS:
        if pattern in combined:
            return f"OAuth refresh timed out ({pattern}) - transient network error, not logged out", True
    return (stderr or stdout).strip()[:300], False


def poll_usage(agy_bin: str, token_raw: str, timeout_s: int = 30) -> PollResult:
    tmp = Path(tempfile.mkdtemp(
        dir="/dev/shm" if os.path.isdir("/dev/shm") else "/tmp"))
    try:
        os.chmod(tmp, 0o700)
        tok_path = tmp / TOKEN_REL
        tok_path.parent.mkdir(parents=True, exist_ok=True)
        tok_path.write_text(token_raw, encoding="utf-8")
        os.chmod(tok_path, 0o600)
        for rel in SESSION_MARKERS:
            marker = tmp / rel
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b"")
            os.chmod(marker, 0o600)

        before_hash = hashlib.sha256(token_raw.encode()).hexdigest()
        env = {**os.environ, "HOME": str(tmp)}
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)

        try:
            proc = subprocess.run(
                [agy_bin, "usage", "--json"],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            return PollResult(
                ok=False,
                returncode=124,
                error=f"agy usage timed out after {timeout_s}s",
                transient=True,
            )

        rotated_token = None
        if tok_path.is_file():
            after_raw = tok_path.read_text(encoding="utf-8")
            if hashlib.sha256(after_raw.encode()).hexdigest() != before_hash:
                rotated_token = merge_rotated_token(token_raw, after_raw)

        if proc.returncode != 0:
            log_path = tmp / CLI_LOG_REL
            cli_log = log_path.read_text(
                encoding="utf-8", errors="replace") if log_path.is_file() else ""
            err, transient = diagnose_failure(
                proc.stderr, proc.stdout, cli_log)
            return PollResult(
                ok=False,
                returncode=proc.returncode,
                error=err,
                transient=transient,
                rotated_token=rotated_token,
            )

        try:
            buckets = parse_usage(proc.stdout)
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            return PollResult(
                ok=False,
                returncode=proc.returncode,
                error=f"unexpected agy JSON output: {e}",
                rotated_token=rotated_token,
            )

        return PollResult(ok=True, buckets=buckets, rotated_token=rotated_token)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
