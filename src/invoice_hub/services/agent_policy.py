"""Pure authorization decisions. Specificity first, deny > ask > allow on ties."""
from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LEVELS = {"summary_only": 0, "redacted": 1, "full": 2}


class AgentError(ValueError):
    def __init__(self, code: str, *, request_id: str = "", status_code: int = 403):
        super().__init__(code)
        self.code, self.request_id, self.status_code = code, request_id, status_code

    def payload(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "request_id": self.request_id}}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    agent_id: str = "*"
    target_id: str = "*"
    company_id: str = "*"
    period: str = "*"
    module: str = "*"
    detail_level: Literal["summary_only", "redacted", "full"] = "redacted"
    action: Literal["allow", "ask", "deny"] = "ask"
    denied_fields: list[str] = Field(default_factory=list, max_length=100)
    max_rows: int = Field(default=200, ge=1, le=200)
    daily_calls: int = Field(default=1000, ge=1, le=100000)
    expires_at: int | None = None


def evaluate(rules: list[dict], context: dict, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    matched = []
    for raw in rules:
        rule = Rule.model_validate(raw).model_dump()
        if rule["expires_at"] is not None and rule["expires_at"] <= now:
            continue
        dimensions = ("agent_id", "target_id", "company_id", "period", "module")
        if all(rule[key] in ("*", context.get(key, "")) for key in dimensions):
            matched.append((sum(rule[k] != "*" for k in dimensions), rule))
    if not matched:
        return {"action": "ask", "detail_level": context["detail_level"], "denied_fields": [],
                "max_rows": 200, "daily_calls": 1000}
    most_specific = max(score for score, _ in matched)
    winners = [rule for score, rule in matched if score == most_specific]
    action = max((r["action"] for r in winners), key={"allow": 0, "ask": 1, "deny": 2}.__getitem__)
    level = min((r["detail_level"] for r in winners), key=LEVELS.__getitem__)
    if action == "allow" and LEVELS[context["detail_level"]] > LEVELS[level]:
        raise AgentError("SCOPE_DENIED")
    return {"action": action, "detail_level": context["detail_level"],
            "denied_fields": sorted({k for r in winners for k in r["denied_fields"]}),
            "max_rows": min(r["max_rows"] for r in winners), "daily_calls": min(r["daily_calls"] for r in winners)}
