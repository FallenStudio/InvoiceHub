"""Fixed read-only shortcuts. The authenticated gateway supplies the target, never the model."""
from __future__ import annotations

import re

from invoice_hub.services.agent_policy import AgentError

MONTH = r"[1-9][0-9]{3}-(0[1-9]|1[0-2])"
HEALTH = "invoicehub.preset_health"
INVOICES = "invoicehub.preset_invoices"
CONSISTENCY = "invoicehub.preset_consistency"
COSTS = "invoicehub.preset_costs"

# Each shortcut delegates to exactly one existing tool, including its module and quota.
PRESETS = {
    HEALTH: ("invoicehub.health", "连接自检", "检查服务与后台是否就绪，后台就绪不代表监控已开启。"),
    INVOICES: ("invoicehub.list_invoices", "发票汇总", "按开票月或全部日期统计。duplicates 是重复文件数，total_amount_valid_count 是去重计价票数，二者含义不同。价税合计不计缺失或冲突金额。请沿用返回的中文标签。"),
    CONSISTENCY: ("invoicehub.consistency_report", "同票核对", "返回全部日期的一致与不一致分组数，不涉及跨公司对账。"),
    COSTS: ("invoicehub.cost_view", "成本同步检查", "返回全部日期的来源、已解析、待处理、待复核和未解析数量。"),
}


def invoice_summary_text(summary):
    # Some clients paraphrase duplicates as the number of valid invoices. Bind labels
    # to the filtered values only, without reconstructing withheld fields or totals.
    labels = {
        "total": "文件数", "recognized": "已识别文件数", "needs_review": "待核对文件数",
        "duplicates": "重复文件数", "total_amount_valid_count": "去重计价票数",
        "total_amount_missing_count": "金额缺失票数", "total_amount_conflict_count": "金额冲突票数",
        "total_amount": "有效票价税合计（元）",
    }
    return "，".join(f"{title} {summary[key] if summary[key] is not None else '未知'}"
                    for key, title in labels.items() if key in summary)


def preset_catalogue():
    for name, (_, title, description) in PRESETS.items():
        properties = {"receipt_id": {"type": "string", "pattern": "^[a-f0-9]{32}$",
                                     "description": "仅在 InvoiceHub 已生成任务指令时原样传回。直接调用请省略。"}}
        if name == INVOICES:
            properties["period"] = {"type": "string", "pattern": f"^{MONTH}$",
                                    "description": "开票月份 YYYY-MM；省略表示全部日期。"}
        yield {"name": name, "description": f"InvoiceHub {title}。{description} 仅已配对活动目录。缺字段或空值表示未知，不按零解释。",
               "inputSchema": {"type": "object", "properties": properties, "additionalProperties": False},
               "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}}


def preset_arguments(name, supplied, target_id):
    if not isinstance(supplied, dict) or (supplied and (name != INVOICES or set(supplied) != {"period"})):
        raise AgentError("INVALID_ARGUMENTS", status_code=422)
    if supplied and (not isinstance(supplied["period"], str) or not re.fullmatch(MONTH, supplied["period"])):
        raise AgentError("INVALID_ARGUMENTS", status_code=422)
    # The single row is discarded. Statistics come from the whole filtered projection before paging.
    args = {"target_id": target_id, "detail_level": "summary_only", **supplied}
    if name in (INVOICES, COSTS):
        args["page_size"] = 1
    return args


def preset_summary(name, payload, denied_fields):
    """Only scalar indicators. Keep missing projections distinct from completed empty ones."""
    denied = set(denied_fields)
    if "summary" in denied:
        raise AgentError("SCOPE_DENIED")
    if name == HEALTH:
        values = {"ok": payload["ok"], "ready": payload["status"] == "ready",
                  "background_ready": payload["background_status"] == "ready"}
        if "status" in denied:
            denied.add("ready")
        if "background_status" in denied:
            denied.add("background_ready")
    elif name == COSTS:
        sync = payload["sync"]
        if payload.get("provisional") or payload.get("updating") or sync.get("sync_state") not in {"fresh", "needs_review", "pending"}:
            raise AgentError("PROJECTION_NOT_READY", status_code=409)
        if "sync" in denied:
            raise AgentError("SCOPE_DENIED")
        values = {key: sync.get(key) for key in ("source_invoice_count", "parsed_invoice_count", "pending_count",
                                                  "review_count", "not_parsed_count")}
    else:
        snapshot = payload["snapshot"]
        if not snapshot.get("source_exists") or snapshot.get("provisional"):
            raise AgentError("PROJECTION_NOT_READY", status_code=409)
        if "stats" in denied or (name == INVOICES and "filtered" in denied):
            raise AgentError("SCOPE_DENIED")
        if name == INVOICES:
            stats = payload["stats"]["filtered"]
            values = {key: stats[key] for key in ("total", "recognized", "needs_review", "duplicates",
                      "total_amount_valid_count", "total_amount_missing_count", "total_amount_conflict_count")}
            # A sum over no usable amounts is not evidence of a zero-valued invoice.
            if not denied.intersection({"amount", "开票金额", "total_amount_valid_count"}):
                values["total_amount"] = stats["total_amount"] if stats["total_amount_valid_count"] else None
        else:
            values = {key: payload["stats"][key] for key in ("total_groups", "consistent_groups", "inconsistent_groups")}
    summary = {k: v for k, v in values.items() if k not in denied}
    if not summary:
        raise AgentError("SCOPE_DENIED")
    return summary
