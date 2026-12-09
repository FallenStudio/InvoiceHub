"""Private credentials and CAS settings. No business payloads are persisted here."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from invoice_hub.bookkeeping.repository import bookkeeping_write_lock, canonical_sha256
from invoice_hub.services.agent_policy import AgentError, Rule
from invoice_hub.storage.files import atomic_write_json

SOURCES = ("workbuddy", "codex", "claude")
SETTING = "agent_gateway.v1"


class AgentMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: Literal["workbuddy", "codex", "claude"]
    token_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    revoked: bool
    target_id: str = Field(min_length=1, max_length=128)
    level: Literal["L0"] = "L0"
    created_at: float = Field(default=0, ge=0)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=1, le=1)
    revision: int = Field(ge=0)
    agents: dict[str, AgentMetadata] = Field(max_length=1000)
    rules: list[Rule] = Field(max_length=500)


def check_path(path: Path) -> None:
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise AgentError("UNSAFE_AGENT_PATH", status_code=409)


def private_directory(path: Path) -> None:
    check_path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        info = path.stat()
        if info.st_uid != os.getuid():
            raise AgentError("UNSAFE_AGENT_PATH", status_code=409)
        path.chmod(0o700)
    else:
        from invoice_hub.platform.agent_pipe import restrict_path
        restrict_path(path)


def private_json(path: Path, data: dict) -> None:
    check_path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    check_path(tmp)
    # Precreate the exact atomic writer's temporary with private permissions; never
    # make a secret briefly world-readable before chmod after os.replace.
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        if os.name == "nt":
            from invoice_hub.platform.agent_pipe import restrict_path
            restrict_path(tmp)
        atomic_write_json(path, data)
    finally:
        tmp.unlink(missing_ok=True)


def read_private(path: Path) -> dict:
    check_path(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 16384:
        raise AgentError("AGENT_NOT_PAIRED")
    if os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise AgentError("AGENT_NOT_PAIRED")
    try:
        return strict_json(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError):
        raise AgentError("AGENT_NOT_PAIRED") from None


def strict_json(raw: str) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result
    value = json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    if not isinstance(value, dict):
        raise ValueError("object required")
    return value


class AgentStore:
    def __init__(self, root: Path, repo):
        # Preserve the lexical path until lstat validation: resolve() would hide a link.
        self.root, self.repo = Path(root).absolute(), repo
        self.lock = threading.RLock()

    @contextmanager
    def write_lock(self):
        with self.lock:
            private_directory(self.root)
            check_path(self.root / ".bookkeeping.write.lock")
            with bookkeeping_write_lock(self.root):
                check_path(self.root)
                yield

    def read(self) -> dict:
        raw = self.repo.get_setting(SETTING)
        if not raw:
            return {"version": 1, "revision": 0, "agents": {}, "rules": []}
        try:
            # Runtime validation must survive PYTHONOPTIMIZE; assert is not an
            # authorization or corruption boundary in a packaged interpreter.
            data = Settings.model_validate(strict_json(raw)).model_dump()
            if any(not re.fullmatch(r"[a-f0-9]{32}", aid) for aid in data["agents"]):
                raise ValueError("invalid agent ID")
            return data
        except (ValueError, KeyError, TypeError):
            raise AgentError("AGENT_SETTINGS_CORRUPT", status_code=409) from None

    def save(self, data: dict, expected: int) -> None:
        # Caller owns domain + cross-process lock. SQLite transaction CAS remains
        # the last guard if another writer does not honor our file lock.
        if self.read()["revision"] != expected:
            raise AgentError("STALE_REVISION", status_code=409)
        data["revision"] = expected + 1
        Settings.model_validate(data)
        with self.repo.session() as conn:
            conn.execute("BEGIN IMMEDIATE")
            raw = conn.execute("SELECT value FROM settings WHERE key=?", (SETTING,)).fetchone()
            current = json.loads(raw["value"])["revision"] if raw else 0
            if current != expected:
                raise AgentError("STALE_REVISION", status_code=409)
            conn.execute("INSERT INTO settings(key,value,updated_at) VALUES(?,?,datetime('now')) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                         (SETTING, json.dumps(data)))

    def public(self) -> dict:
        data = self.read()
        return {**data, "agents": {aid: {k: v for k, v in agent.items() if k != "token_hash"}
                                   for aid, agent in data["agents"].items()}}

    def preview(self, action: str, args: dict) -> dict:
        if action == "pair":
            if set(args) != {"source", "target_id", "detail_level"} or args["source"] not in SOURCES:
                raise AgentError("INVALID_ARGUMENTS", status_code=422)
            Rule(detail_level=args["detail_level"])
            if not isinstance(args["target_id"], str) or not 0 < len(args["target_id"]) <= 128:
                raise AgentError("INVALID_ARGUMENTS", status_code=422)
        elif action == "rules":
            if set(args) != {"rules"} or not isinstance(args["rules"], list) or len(args["rules"]) > 500:
                raise AgentError("INVALID_ARGUMENTS", status_code=422)
            for rule in args["rules"]:
                Rule.model_validate(rule)
        elif action == "revoke":
            if set(args) != {"agent_id"} or args["agent_id"] not in self.read()["agents"]:
                raise AgentError("AGENT_NOT_PAIRED")
        else:
            raise AgentError("INVALID_ARGUMENTS", status_code=422)
        revision = self.read()["revision"]
        plan = {"action": action, "args": args, "revision": revision}
        return {**plan, "preview_hash": canonical_sha256(plan)}

    def apply(self, plan: dict) -> dict:
        with self.write_lock():
            fresh = self.preview(plan["action"], plan["args"])
            if plan != fresh:
                raise AgentError("STALE_REVISION", status_code=409)
            data = self.read()
            action, args = plan["action"], plan["args"]
            if action == "pair":
                aid, token = secrets.token_hex(16), secrets.token_urlsafe(32)
                credential = self.root / (args["source"] + ".json")
                # A corrupt private file is evidence, not an empty configuration.
                if credential.exists():
                    previous = read_private(credential)
                    if set(previous) != {"agent_id", "token"} or previous["agent_id"] not in data["agents"]:
                        raise AgentError("AGENT_NOT_PAIRED")
                private_json(self.root / (aid + ".json"), {"key": secrets.token_hex(32)})
                # A source's old token becomes unusable before its replacement is published.
                for agent in data["agents"].values():
                    if agent["source"] == args["source"]:
                        agent["revoked"] = True
                data["agents"][aid] = {"source": args["source"], "token_hash": hashlib.sha256(token.encode()).hexdigest(),
                                       "revoked": False, "target_id": args["target_id"], "level": "L0",
                                       "created_at": time.time()}
                data["rules"].append(Rule(agent_id=aid, target_id=args["target_id"], action="allow",
                                                detail_level=args["detail_level"]).model_dump())
            elif action == "rules":
                data["rules"] = [Rule.model_validate(r).model_dump() for r in args["rules"]]
            else:
                data["agents"][args["agent_id"]]["revoked"] = True
            self.save(data, plan["revision"])
            if action == "pair":
                # Publish credentials last: a crash can leave a non-usable key,
                # but cannot publish a token without its committed authorization.
                private_json(credential, {"agent_id": aid, "token": token})
            return self.public()
