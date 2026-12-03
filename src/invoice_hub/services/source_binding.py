"""Company-facing identities and data from one published read-only projection."""

from dataclasses import dataclass, field
import re
from typing import Literal

from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.storage.source_adapters import SourceError


BINDING_ROLES = frozenset({"cost_invoice_dir", "issued_invoice_dir"})
SOURCE_ID = re.compile(r"[0-9a-f]{32}")


def normalize_binding(raw: dict | None) -> dict | None:
    if raw is None:
        return None
    if (not isinstance(raw, dict) or set(raw) - {"company_id", "role", "scope_parent_id", "binding_revision"}
            or not isinstance(raw.get("company_id"), str) or not 1 <= len(raw["company_id"]) <= 100
            or not isinstance(raw.get("role"), str) or raw["role"] not in BINDING_ROLES):
        raise SourceError("公司来源绑定无效。", "invalid_binding")
    scope = raw.get("scope_parent_id", "")
    revision = raw.get("binding_revision", 0)
    if (not isinstance(scope, str) or (scope and not SOURCE_ID.fullmatch(scope))
            or type(revision) is not int or revision < 0):
        raise SourceError("公司来源范围或绑定版本无效。", "invalid_binding")
    return {"company_id": raw["company_id"], "role": raw["role"],
            "scope_parent_id": scope, "binding_revision": revision}


def remote_unsupported() -> CompanyRegistryError:
    return CompanyRegistryError(
        "read_only_remote_unsupported", "服务器绑定只提供此模块的只读数据。请在服务器来源中管理连接与汇总。",
        status_code=409,
    )


@dataclass(frozen=True)
class ReadOnlyProjectionSnapshot:
    source_kind: Literal["local", "server_source"]
    source_id: str | None
    binding_revision: int
    scope_parent_id: str = ""
    name: str = ""
    connection: str = "offline"
    generation: str | None = None
    last_complete_at: str | None = None
    last_verified_at: str | None = None
    snapshot_state: Literal["none", "current", "stale", "unknown"] = "none"
    coverage: dict = field(default_factory=dict)
    items: tuple[dict, ...] = ()
    cost_rows: tuple[dict, ...] = ()
    check_rows: tuple[dict, ...] = ()
    content_sha256: str = ""
    read_only: Literal[True] = True

    def metadata(self) -> dict:
        return {
            "source_kind": self.source_kind, "source_id": self.source_id,
            "binding_revision": self.binding_revision, "scope_parent_id": self.scope_parent_id,
            "generation": self.generation, "last_complete_at": self.last_complete_at,
            "last_verified_at": self.last_verified_at, "snapshot_state": self.snapshot_state,
            "connection": self.connection, "coverage": dict(self.coverage), "read_only": self.read_only,
        }
