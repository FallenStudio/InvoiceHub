"""Pure parsers for the public directory and browser-only file metadata."""
from __future__ import annotations

import re

ZNHD_COLUMNS = {"政策法规": "180", "问题解答": "181", "常用资料": "182", "表证单书": "183", "办税指南": "184"}
GUIDE_SOURCE = "chinatax_12366_guide"
TAX_SITE = "https://12366.chinatax.gov.cn"

# These paths are for explicit clicks only. In particular, static.tpass is
# never a provider host, and no client-supplied file path reaches a transport.
_MATERIAL = re.compile(
    r"https://static\.tpass\.chinatax\.gov\.cn/znhd/znzsNsrd/gy/v1/download/upload/material/"
    r"[0-9]{1,10}/[0-9]{8}/[A-Fa-f0-9]{32}\.(?i:pdf|docx?|xlsx?|pptx?|zip|rar|png|jpe?g)"
)
_FILE = re.compile(r"https://12366\.chinatax\.gov\.cn/sscx/downloadFile\?fileid=[0-9]{1,40}")
_GUIDE_LABELS = (
    "事项名称", "申请条件", "设定依据", "办理材料", "报送资料", "办理地点", "办理机构", "收费标准",
    "办理时间", "办理时限", "联系电话", "办理流程", "办理渠道", "纳税人注意事项", "适用对象",
)
_SECTION = re.compile(r"(?m)^[ \t]*(?:#{1,6}\s*)?【(" + "|".join(_GUIDE_LABELS) + r")】[ \t]*")


def guide_markdown(text: str) -> str:
    """Retain paragraph order and use headings understood by the existing safe renderer."""
    return _SECTION.sub(r"## 【\1】\n\n", text).strip()


def guide_matches(row: dict, topic: str, label: str) -> bool:
    # The directory publishes BH, but list rows can leave MLBH blank.
    # Match a whole MLMC path component, including 清税注销-税务注销.
    if row.get("MLBH") not in ("", None):
        return str(row["MLBH"]) == topic
    group = re.sub(r"^[0-9]+-", "", label)
    path = _label(row.get("MLMC"), 250)
    return bool(group and (path == group or path.startswith(group + "-")
                           or (group == "税务注销" and path == "清税注销-税务注销")))


def _label(value: object, limit: int) -> str:
    if not isinstance(value, str) or len(value) > limit or re.search(r"[<>\x00-\x1f\x7f]", value):
        return ""
    return value.strip()


def catalog_nodes(source_id: str, rows: object) -> list[dict]:
    """Project only public labels, validated IDs and parentage; reject ambiguous branches."""
    seen: set[str] = set()
    result: list[dict] = []

    def append(node, parent, group, category, depth):
        if not isinstance(node, dict) or depth > 12 or len(result) >= 5000:
            raise ValueError
        guide = group == "guide"
        key = str(node.get("BH" if guide else "value"))
        label = _label(node.get("MC" if guide else "label"), 120)
        if not re.fullmatch(r"[1-9][0-9]{0,6}", key) or key in seen or not label:
            raise ValueError
        if not guide and str(node.get("parentId")) != (parent or "0"):
            raise ValueError
        if group == "business" and depth == 1:
            category = ZNHD_COLUMNS.get(label)
            if not category:
                raise ValueError
        seen.add(key)
        result.append({"id": key, "parent_id": parent, "label": label, "group": group, "category": category})
        children = None if guide else node.get("children")
        if children is not None:
            if not isinstance(children, list):
                raise ValueError
            for child in children:
                append(child, key, group, category, depth + 1)

    if not isinstance(rows, list) or not rows:
        raise ValueError
    for row in rows:
        if source_id == GUIDE_SOURCE:
            append(row, "", "guide", "", 0)
        elif isinstance(row, dict) and row.get("value") in (37290, 37291):
            append(row, "", "business" if row["value"] == 37290 else "scene", "", 0)
    if not result or source_id != GUIDE_SOURCE and not any(node["parent_id"] for node in result):
        raise ValueError
    return result


def attachments(rows: object, *, code: str | None = None) -> list[dict]:
    if not isinstance(rows, list):
        return []
    entries = {}
    for row in rows[:100]:
        if not isinstance(row, dict):
            continue
        url: object
        if code is not None:
            if row.get("fileglid") != code or not isinstance(row.get("fileid"), str):
                continue
            url = f"{TAX_SITE}/sscx/downloadFile?fileid={row['fileid']}"
            name, size, pattern = row.get("filename"), None, _FILE
        else:
            if row.get("Del") not in (False, None):
                continue
            url = row.get("Path")
            name, size, pattern = row.get("Name"), row.get("FileSize"), _MATERIAL
        label = _label(name, 250)
        if not label or not isinstance(url, str) or not pattern.fullmatch(url):
            continue
        if type(size) is not int or not 0 <= size < 2**53:
            size = None
        entries[url] = {"name": label, "size_bytes": size, "url": url}
    return list(entries.values())


def cached_attachments(rows: object, *, law: bool) -> list[dict]:
    """Recheck persisted browser targets before exposing them to a reader."""
    if not isinstance(rows, list):
        return []
    allowed = _FILE if law else _MATERIAL
    result = []
    for entry in rows[:100]:
        if not isinstance(entry, dict):
            continue
        url, size = entry.get("url"), entry.get("size_bytes")
        name = _label(entry.get("name"), 250)
        if isinstance(url, str) and allowed.fullmatch(url) and name:
            result.append({"name": name, "url": url, "size_bytes": size if type(size) is int and 0 <= size < 2**53 else None})
    return result
