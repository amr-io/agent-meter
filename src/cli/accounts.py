#!/usr/bin/env python3
"""Manage agy OAuth sessions in AWS SSM Parameter Store. Works only on Linux."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

SLUG_RE = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")
TOKEN_REL_PATH = Path(
    ".gemini/antigravity-cli/antigravity-oauth-token-unified")
PARAM_TAGS = [
    {"Key": "Project", "Value": "agent-meter"},
    {"Key": "ManagedBy", "Value": "cli"},
]


def find_agy() -> str:
    found = shutil.which("agy")
    if found:
        return found
    fallback = Path.home() / ".local/bin/agy"
    if fallback.is_file():
        return str(fallback)
    sys.exit(
        "error: 'agy' not found on PATH or ~/.local/bin/agy. Please install it first.")


def make_ram_home() -> Path:
    base = "/dev/shm" if os.path.isdir("/dev/shm") else None
    tmp = Path(tempfile.mkdtemp(prefix="agy_acc_", dir=base))
    os.chmod(tmp, 0o700)
    return tmp


def login_and_read_token(agy_bin: str) -> tuple[str, dict]:
    tmp_home = make_ram_home()

    try:
        env = os.environ.copy()
        env["HOME"] = str(tmp_home)
        # Force clean file-backed token storage
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)

        res = subprocess.run([agy_bin, "login", "--no-browser"], env=env)
        if res.returncode != 0:
            sys.exit(
                f"error: 'agy login' failed with exit code {res.returncode}")

        token_path = tmp_home / TOKEN_REL_PATH
        if not token_path.is_file():
            sys.exit(f"error: token file not found at {token_path}")

        usage = subprocess.run(
            [agy_bin, "usage", "--json"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        if usage.returncode != 0:
            sys.exit(
                f"error: 'agy usage' failed with exit code {usage.returncode}")

        raw = token_path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            sys.exit(f"error: failed to parse token JSON: {exc}")

        if not data.get("id_token_email"):
            sys.exit("error: token JSON missing required fields (id_token_email)")
        if not data.get("token", {}).get("refresh_token"):
            sys.exit("error: token JSON missing required fields (refresh_token)")

        return raw, data
    finally:
        shutil.rmtree(tmp_home, ignore_errors=True)


def email_to_slug(email: str) -> str:
    slug = email.strip().lower().replace("@", "_at_")
    slug = re.sub(r"[^a-zA-Z0-9_.-]", "_", slug)
    return slug[:64]


def param_name(prefix: str, slug: str) -> str:
    return f"{prefix.rstrip('/')}/{slug}"


def cmd_add(args: argparse.Namespace, ssm, _ddb) -> None:
    if args.slug and not SLUG_RE.match(args.slug):
        sys.exit(f"error: invalid slug '{args.slug}' (allowed: a-zA-Z0-9_.-)")

    agy_bin = find_agy()
    raw, data = login_and_read_token(agy_bin)
    email = data["id_token_email"]
    tier = data.get("tier_display_name", "unknown")
    slug = args.slug or email_to_slug(email)
    new_param_name = param_name(args.prefix, slug)

    try:
        ssm.put_parameter(
            Name=new_param_name,
            Value=raw,
            Type="SecureString",
            Overwrite=False,
            Description=f"agy account for {email} (tier: {tier})",
            Tags=PARAM_TAGS,
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ParameterAlreadyExists":
            sys.exit(
                f"error: parameter '{new_param_name}' already exists. Use 'update' to overwrite.")
        raise

    print(
        f"added '{slug}' ({email}, tier: {tier}) to SSM at '{new_param_name}'")


def cmd_update(args: argparse.Namespace, ssm, _ddb) -> None:
    parameter_name = param_name(args.prefix, args.slug)

    try:
        existing = ssm.get_parameter(Name=parameter_name, WithDecryption=True)[
            "Parameter"]["Value"]
        old_email = json.loads(existing).get("id_token_email", "")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ParameterNotFound":
            sys.exit(
                f"error: parameter '{parameter_name}' does not exist. Use 'add' to create it.")
        raise

    agy_bin = find_agy()
    raw, data = login_and_read_token(agy_bin)
    new_email = data["id_token_email"]
    tier = data.get("tier_display_name", "unknown")

    if old_email and old_email.lower() != new_email.lower() and not args.force:
        sys.exit(
            f"error: existing email '{old_email}' does not match new email '{new_email}'. Use '--force' to overwrite anyway.")

    ssm.put_parameter(
        Name=parameter_name,
        Value=raw,
        Type="SecureString",
        Overwrite=True,
        Description=f"agy account for {new_email} (tier: {tier})"
    )
    ssm.add_tags_to_resource(
        ResourceType="Parameter",
        ResourceId=parameter_name,
        Tags=PARAM_TAGS,
    )

    print(
        f"updated '{args.slug}' ({new_email}, tier: {tier}) in SSM at '{parameter_name}'")


def cmd_list(args: argparse.Namespace, ssm, _ddb) -> None:
    paginator = ssm.get_paginator("get_parameters_by_path")
    params = []
    for page in paginator.paginate(Path=args.prefix, WithDecryption=False):
        params.extend(page.get("Parameters", []))

    if not params:
        print(f"no accounts found under {args.prefix}")
        return

    print(f"{'SLUG':<36} {'VER':<5} {'LAST MODIFIED'}")
    for p in sorted(params, key=lambda x: x["Name"]):
        slug = p["Name"].rsplit("/", 1)[-1]
        ts = p["LastModifiedDate"].strftime("%Y-%m-%d %H:%M UTC")
        print(f"{slug:<36} v{p['Version']:<4} {ts}")


def cmd_remove(args: argparse.Namespace, ssm, ddb) -> None:
    parameter_name = param_name(args.prefix, args.slug)
    email = ""
    try:
        raw = ssm.get_parameter(Name=parameter_name, WithDecryption=True)[
            "Parameter"]["Value"]
        email = json.loads(raw).get("id_token_email", "")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ParameterNotFound":
            sys.exit(f"error: '{args.slug}' not found in SSM.")
        raise

    ssm.delete_parameter(Name=parameter_name)
    print(f"Deleted SSM parameter {parameter_name}")

    if email and args.table:
        try:
            ddb.delete_item(TableName=args.table, Key={
                "pk": {"S": "LATEST"},
                "sk": {"S": f"agy#{email.lower()}"}
            })
        except ClientError as e:
            print(
                f"warning: failed to delete item from DynamoDB table '{args.table}': {e}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", default=os.getenv("AWS_PROFILE"),
                        help="AWS CLI profile (optional on EC2)")
    common.add_argument("--region", default=os.getenv("AWS_REGION"),
                        help="AWS region (defaults to AWS_REGION or AWS profile config)")
    common.add_argument("--prefix", default="/agent-meter/sessions/agy",
                        help="SSM parameter path prefix")
    common.add_argument("--table", default="agent-meter-quotas",
                        help="DynamoDB table name for remove cleanup")

    p = argparse.ArgumentParser(
        description="Manage agy accounts in AWS SSM Parameter Store.",
        parents=[common],
    )

    sub = p.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser(
        "add", parents=[common], help="Log in interactively a new agy account and store in SSM")
    p_add.add_argument(
        "--slug", help="Optional custom slug (defaults to sanitized email)")
    p_add.set_defaults(func=cmd_add)

    p_update = sub.add_parser(
        "update", parents=[common], help="Re-login an existing account slug")
    p_update.add_argument(
        "slug", help="Account slug to update")
    p_update.add_argument(
        "--force", help="Overwrite existing session even if email is different", action="store_true")
    p_update.set_defaults(func=cmd_update)

    p_list = sub.add_parser(
        "list", parents=[common], help="List all agy accounts in SSM (Encrypted)")
    p_list.set_defaults(func=cmd_list)

    p_remove = sub.add_parser(
        "remove", parents=[common], help="Remove an account from SSM and DynamoDB LATEST if exists")
    p_remove.add_argument(
        "slug", help="Account slug to remove")
    p_remove.set_defaults(func=cmd_remove)

    return p


def main():
    args = build_parser().parse_args()
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    ssm = session.client("ssm")  # ssot for accounts sessions
    # for removing accounts if they exist in the table
    ddb = session.client("dynamodb")
    try:
        args.func(args, ssm, ddb)
    except KeyboardInterrupt:
        sys.exit("\naborted.")
    except Exception as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
