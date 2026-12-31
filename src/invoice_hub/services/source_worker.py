"""Spawn-safe source job. A blocked SMB call cannot hold an API lock or defeat cancel."""
import hashlib
import os
import shutil
import uuid
from dataclasses import asdict
from pathlib import Path

from invoice_hub.domain.models import utc_now_text
from invoice_hub.extraction import is_valid_money
from invoice_hub.extraction.classification import CLASSIFICATION_STATUS_OK
from invoice_hub.platform.host_rpc import MAX_CREDENTIAL_BYTES
from invoice_hub.storage.files import atomic_write_json, read_csv_rows
from invoice_hub.storage.source_adapters import (
    ChangeCursorInvalid,
    ChangeCursorProtocol,
    SourceError,
    adapter,
)
from invoice_hub.storage.source_cache import obtain
from invoice_hub.storage.source_journal import checked_cursor, load_cursor, replay

_INVOICE_SUFFIXES = {".pdf", ".ofd", ".xml"}


def _invoice_status(record: dict) -> str:
    if record.get("duplicate"):
        return "重复发票"
    if str(record.get("classification_status") or "").strip() != CLASSIFICATION_STATUS_OK:
        return "待核对"
    required = (record.get("seller"), record.get("invoice_number"))
    return "已识别" if all(str(value or "").strip() for value in required) and is_valid_money(str(record.get("amount") or "")) else "待核对"


def _file_format(name: str) -> str:
    suffix = Path(name).suffix.lower().lstrip(".")
    return suffix.upper() if suffix in {"pdf", "ofd", "xml"} else ""


def worker(pipe, profile, private_root, kind, data):
    if os.name != "nt":
        os.setsid()
    root, connection = Path(private_root), None
    def report(payload):
        pipe.send({"progress": payload})
    try:
        if kind == "probe":
            from invoice_hub.storage.source_adapters.sftp import probe
            result = {"keys": probe(profile)}
        else:
            if profile["protocol"] == "sftp" and profile.get("auth_mode", "ssh_agent") != "ssh_agent":
                connection = adapter(
                    profile, root, secret=pipe.recv_bytes(MAX_CREDENTIAL_BYTES),
                    auth_scratch=Path(data["auth_scratch"]), askpass_executable=data["askpass_executable"],
                )
            else:
                connection = adapter(profile, root)
            if kind in {"scan", "summary"} and isinstance(connection, ChangeCursorProtocol):
                result = {"cursor_snapshot": synchronize_cursor(connection, root, profile, kind, data, report)}
            elif kind == "scan":
                result = {"entries": connection.entries(report), "root_identity": connection.root_identity,
                          "strength": connection.strength}
            elif kind == "summary" and data.get("committed_cursor") is not None:
                raise SourceError("来源已不支持续接变更，请先完整刷新目录。", "source_changed")
            elif kind == "download":
                all_cached = dict(data.get("all_cached") or {})
                pinned = set(data.get("pinned_objects") or ())
                batch = data.get("download_entries")
                if batch:
                    cached_map = {}
                    downloaded = 0
                    existing = data.get("cached_map") or {}
                    for index, entry in enumerate(batch):
                        _path, info, fresh = obtain(
                            connection, root, entry, existing.get(entry["id"]), report,
                            budget=profile["cache_budget"], verify=True,
                            cached_map=all_cached, pinned_objects=pinned,
                        )
                        cached_map[entry["id"]] = info
                        all_cached[entry["id"]] = info
                        if info.get("object"):
                            pinned.add(info["object"])
                        downloaded += int(fresh)
                        report({"phase": "downloading", "completed": index + 1, "total": len(batch),
                                "downloaded": downloaded, "cache_entry": entry["id"], "cache_info": info})
                    result = {"cached_map": cached_map, "all_cached": all_cached, "downloaded": downloaded}
                else:
                    path, info, downloaded = obtain(
                        connection, root, data["entry"], data.get("cached"), report,
                        budget=profile["cache_budget"], verify=True,
                        cached_map=all_cached, pinned_objects=pinned,
                    )
                    all_cached[data["entry"]["id"]] = info
                    result = {"cached": info, "all_cached": all_cached, "downloaded": int(downloaded)}
            else:
                result = summarize(connection, root, profile, data, report)
        pipe.send({"result": result})
    except BaseException as exc:
        code = exc.code if isinstance(exc, SourceError) else "source_unavailable"
        message = str(exc) if isinstance(exc, SourceError) else "来源读取或解析失败；保留上次完整结果。"
        pipe.send({"error": {"code": code, "message": message}})
    finally:
        if connection:
            connection.close()
        pipe.close()


def synchronize_cursor(connection, root, profile, kind, data, report):
    sid, scope = profile["id"], profile["root"]
    expected_root = data.get("cursor_root_identity")
    if expected_root is not None and expected_root != connection.root_identity:
        raise SourceError("来源根身份已变化，不能续接或发布旧来源。", "root_changed")

    prior, fallback_reason, enumerated = None, "", 0
    mode = "delta"
    if data.get("committed_cursor") is not None:
        try:
            prior = load_cursor(data["committed_cursor"])
            rows, terminal, count = replay(connection, root, sid, data["entries"], prior, scope, report)
        except ChangeCursorInvalid as exc:
            fallback_reason = exc.code
    if prior is None or fallback_reason:
        mode = "baseline"
        report({"phase": "scanning", "reconcile_reason": fallback_reason})
        # Read the watermark first. The adapter pins the complete baseline listing
        # there; replay then covers changes made while the listing was in flight.
        try:
            baseline = checked_cursor(connection.begin_baseline())
            if prior is not None and prior.scope_revision != baseline.scope_revision and fallback_reason != "permission_changed":
                fallback_reason = "scope_changed"
                report({"phase": "scanning", "reconcile_reason": fallback_reason})
            listing = connection.entries(report)
            enumerated = len(listing)
            rows, terminal, count = replay(connection, root, sid, listing, baseline, scope, report)
        except (OSError, SourceError) as exc:
            if fallback_reason in {"scope_changed", "permission_changed"}:
                raise SourceError("授权范围变化且完整核对未完成，旧预览已暂停。", "auth_required") from exc
            raise

    for row in rows:
        identity = f'{sid}\0{terminal.journal_id}\0{row["file_id"]}'
        row["id"] = hashlib.sha256(identity.encode()).hexdigest()[:32]
    rows.sort(key=lambda row: row["relative"])
    old_entries = {row["id"]: row for row in data["entries"]}
    same_scope = prior is not None and (prior.journal_id, prior.scope_revision) == (terminal.journal_id, terminal.scope_revision)
    same_view = same_scope and {row["id"]: row for row in rows} == old_entries
    generation = data["generation"] if same_view else uuid.uuid4().hex
    summaries = dict(data["summaries"])
    scopes = set(summaries) if not same_view else set()
    if not same_view:
        summaries.clear()
    requested = str(data.get("scope_parent_id") or "") if kind == "summary" else None
    if requested is not None:
        scopes.add(requested)

    old_cache = data["cached"]
    cached = {
        row["id"]: old_cache[row["id"]] for row in rows
        if same_scope and row["id"] in old_cache and old_entries.get(row["id"], {}).get("name") == row["name"]
        and old_cache[row["id"]]["version"] == row["version"]
    }
    # While staging new projections, eviction cannot remove the complete prior
    # view's original copies (or mutate its cache index via progress messages).
    pinned = set(data.get("pinned_objects") or ()) | {info["object"] for info in old_cache.values()}
    directories = {row["id"]: row for row in rows if row["kind"] == "directory"}
    downloaded = parsed = 0
    for scope_id in sorted(scopes):
        directory = directories.get(scope_id)
        if scope_id and directory is None:
            if scope_id == requested:
                raise SourceError("所选目录已不在现有授权范围，请先刷新目录。", "source_changed")
            continue
        result = summarize(connection, root, profile, {
            "entries": rows, "cached": cached, "generation": generation,
            "pinned_objects": pinned | {info["object"] for info in cached.values()},
            "scope_parent_id": scope_id, "scope_prefix": directory["relative"] + "/" if directory else "",
            "scope_name": directory["name"] if directory else profile["name"],
            "full": scope_id == requested and data.get("full", False),
            "verify": scope_id == requested and data.get("verify", False),
            **data.get("summary_contexts", {}).get(scope_id, {}),
        }, report, cursor_verified=True)
        view, cached = result["summary"], result["cached"]
        summaries[scope_id] = view["generation"]
        downloaded += view["downloaded"]
        parsed += view["stats"]["parsed"]
    # Downloads verify the exact version in this candidate. Events past terminal
    # (including those arriving during parsing) are deliberately left for replay.
    return {"manifest_id": uuid.uuid4().hex, "generation": generation, "entries": rows, "cached": cached,
            "summaries": summaries, "committed_cursor": asdict(terminal),
            "root_identity": connection.root_identity, "fingerprint": profile.get("fingerprint"),
            "last_complete_at": utc_now_text(), "strength": connection.strength,
            "change_sync": {"mode": mode, "fallback_reason": fallback_reason, "enumerated": enumerated,
                            "changes": count, "downloaded": downloaded, "parsed": parsed}}


def summarize(connection, root, profile, data, report, *, cursor_verified=False):
    from invoice_hub.projections.cost_analysis import build_cost_analysis_outputs
    from invoice_hub.projections.summary import build_summary
    from invoice_hub.services.company_ledger import build_invoice_ledger
    from invoice_hub.storage.parse_cache import ParseCache

    scope_prefix = str(data.get("scope_prefix") or "")
    scope_parent_id = str(data.get("scope_parent_id") or "")
    scope_name = str(data.get("scope_name") or profile["name"])
    # Scoped summarization only pulls and parses invoice files under the chosen directory
    # (and skips macOS AppleDouble ._ metadata files created on SMB shares).
    rows = [
        entry for entry in data["entries"]
        if entry["kind"] == "file"
        and (not scope_prefix or entry["relative"].startswith(scope_prefix))
        and not entry["name"].startswith("._")
        and Path(entry["name"]).suffix.lower() in _INVOICE_SUFFIXES
    ]
    cached, files, mapping, downloaded = dict(data["cached"]), [], {}, 0
    pinned = set(data.get("pinned_objects") or ())
    for index, entry in enumerate(rows):
        # Standard SFTP has no stable file ID. Daily/explicit content verification is
        # honest about weak metadata; reconnection alone cannot prove an unchanged body.
        old = cached.get(entry["id"])
        verify = data.get("verify", False) or not old or (
            not cursor_verified and old.get("verified_at", "")[:10] != utc_now_text()[:10]
        )
        path, info, fresh = obtain(
            connection, root, entry, old, report,
            budget=profile["cache_budget"], verify=verify,
            cached_map=cached, pinned_objects=pinned,
        )
        cached[entry["id"]] = info
        if info.get("object"):
            pinned.add(info["object"])
        downloaded += int(fresh)
        if str(path) not in mapping:
            files.append(path)
        mapping.setdefault(str(path), []).append(entry)
        progress = {"phase": "downloading", "completed": index + 1, "total": len(rows), "downloaded": downloaded}
        if not cursor_verified:
            progress.update(cache_entry=entry["id"], cache_info=info)
        report(progress)
    generation = uuid.uuid4().hex
    stage = root / (".summary-" + generation)
    stage.mkdir()
    try:
        report({"phase": "parsing", "completed": 0, "total": len(files)})
        cost_failed_count = 0
        cost_error = ""
        checks = []
        with ParseCache(root, verify=data.get("verify", False), rebuild=data.get("full", False)) as cache:
            from invoice_hub.projections import cost_analysis as _cost_analysis
            from invoice_hub.projections import summary as _summary

            summary = build_summary(root / "objects", stage, cache=cache, files=files,
                                    progress=lambda done, total: report({"phase": "parsing", "completed": done, "total": total}))
            metadata = [{"源文件": r["source_path"], "销售方": r["seller"], "购买方": r["buyer"], "发票号码": r["invoice_number"],
                         "开票日期": r["invoice_date"], "开票金额": r["amount"], "除税价": r["pretax_amount"], "税金": r["tax_amount"],
                         "发票大类": r["invoice_type"], "特定业务类型": r["business_type"], "类型识别状态": r["classification_status"]} for r in summary["records"]]
            # Mixed SMB folders often contain non-invoice PDFs (statements, contracts). Keep header
            # summary intact and surface cost detail failures as explicit diagnostics instead of
            # discarding the whole batch.
            try:
                cost = build_cost_analysis_outputs(root / "objects", stage, invoice_metadata=metadata, cache=cache,
                                                   source_files=files, company_taxpayer=lambda: data.get("taxpayer"),
                                                   on_checks=checks.extend,
                                                   source_identity=lambda path: mapping[str(path)][0]["id"])
                cost_failed_count = int(cost.get("failed_count") or 0)
                if cost_failed_count:
                    cost_error = f"有 {cost_failed_count} 个文件未能解析成本明细，已保留票头汇总供核对。"
            except Exception as exc:
                if cursor_verified:
                    # Per-file diagnoses are a complete view with explicit
                    # omissions; a failed projection write cannot consume events.
                    raise SourceError("成本汇总生成失败，变更游标未提交。", "projection_failed") from exc
                cost_failed_count = len(files)
                cost_error = "部分文件成本明细解析失败，已保留票头汇总供核对。"
            stats = cache.stats()
            try:
                active_obj_paths = {
                    str((root / "objects" / info["object"]).absolute())
                    for info in cached.values()
                    if isinstance(info, dict) and info.get("object")
                }
                cache.prune(
                    active_paths=active_obj_paths,
                    version_prefixes={
                        "invoice": str(_summary.PARSER_VERSION),
                        "cost": str(_cost_analysis.COST_PARSER_VERSION),
                    },
                )
            except Exception:
                pass
        # A second complete enumeration closes the scan/download window for this scope.
        # Scoped comparison avoids unrelated changes in sibling folders aborting this folder.
        if not cursor_verified:
            fresh = connection.entries(report)

            def compact(entries):
                return sorted(
                    (e["relative"], e["kind"], e["version"])
                    for e in entries
                    if not scope_prefix or e["relative"].startswith(scope_prefix)
                )

            if compact(fresh) != compact(data["entries"]):
                raise SourceError("汇总期间当前目录内容已变化，请刷新目录后重试。", "source_changed")
        items = []
        for record in summary["records"]:
            status = _invoice_status(record)
            for entry in mapping[record["source_path"]]:
                items.append({
                    "entry_id": entry["id"],
                    "invoice_key": entry["id"],
                    "relative": entry["relative"],
                    "invoice_number": record.get("invoice_number", ""),
                    # Never expose a cache path or merge unrelated unnumbered invoices.
                    # The shared family selector falls back to this opaque source identity.
                    "source_path": entry["id"],
                    "source_file": entry["name"],
                    "file_format": _file_format(entry["name"]),
                    "invoice_type": record.get("invoice_type", ""),
                    "business_type": record.get("business_type", ""),
                    "classification_status": record.get("classification_status", ""),
                    "classification_issue": record.get("classification_issue", ""),
                    "tax_rate": record.get("tax_rate", ""),
                    "invoice_date": record.get("invoice_date", ""),
                    "amount": record.get("amount", ""),
                    "tax_amount": record.get("tax_amount", ""),
                    "pretax_amount": record.get("pretax_amount", ""),
                    "seller": record.get("seller", ""),
                    "buyer": record.get("buyer", ""),
                    "duplicate": bool(record.get("duplicate", False)),
                    "status": status,
                })
        detail_csv = stage / "成本发票明细.csv"
        detail = read_csv_rows(detail_csv) if detail_csv.exists() else []
        entries_by_id = {entry["id"]: entry for entry in rows}
        for row in detail:
            entry = entries_by_id[row["源文件"]]
            row["相对路径"] = entry["relative"]
            row["源文件名"] = entry["name"]
        detail_numbers = {row["发票号码"] for row in detail if row["发票号码"]}
        missing_detail = {item["invoice_number"] for item in items if item["status"] == "已识别"} - detail_numbers
        if missing_detail and not cost_error:
            cost_error = f"有 {len(missing_detail)} 张已识别发票缺少成本明细，成本结果待核对。"
        # Carry the exact cost parser's classification evidence into the same published
        # generation. Company inventory and quotes use the selected cost-family member.
        tax_checks = [
            {key: row[key] for key in ("源文件", "发票大类", "特定业务类型", "类型识别状态")}
            for row in checks
        ]
        now = utc_now_text()
        verified = [cached[e["id"]].get("verified_at", "") for e in rows]
        result = {"generation": generation, "source_generation": data["generation"], "last_complete_at": now,
                  "last_verified_at": (min(verified) or None) if verified else now,
                  "scope_parent_id": scope_parent_id, "scope_prefix": scope_prefix, "scope_name": scope_name,
                  "binding": data.get("binding"), "check_rows": tax_checks,
                  "items": items, "cost_rows": detail, "cost_failed_count": cost_failed_count,
                  "cost_missing_detail_count": len(missing_detail), "cost_error": cost_error,
                  "stats": stats, "downloaded": downloaded,
                  "ledger": build_invoice_ledger(items, []), "strength": connection.strength,
                  "scope": "来源票面只读汇总；公司统计按确认的来源范围读取，做账与税款各自核对。"}
        atomic_write_json(stage / "view.json", result)
        target = root / "summary-generations" / generation
        target.parent.mkdir(exist_ok=True)
        stage.rename(target)
        return {"summary": result, "cached": cached, "scope_parent_id": scope_parent_id}
    finally:
        if stage.exists():
            shutil.rmtree(stage)
