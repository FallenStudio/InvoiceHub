"""Read-only documentation check before finishing an InvoiceHub handoff task."""

import argparse
from pathlib import Path
from subprocess import TimeoutExpired

from scripts.dev import agent_handoff

ROOT = Path(__file__).resolve().parents[2]
CHANGELOG = "CHANGELOG.md"
FILE_MAP = "docs/architecture/FILE_MAP.md"


def _present(snapshot):
    # A worktree deletion stays in the Git index until staged. Treat it like a
    # staged deletion so both paths of a move participate in the map check.
    return {name: item for name, item in snapshot["files"].items() if item["kind"] != "missing"}


def check_changes(before, after):
    old, new = _present(before), _present(after)
    changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
    if not changed:
        return [], []

    def updated(name):
        item = new.get(name, {})
        return item.get("kind") == "file" and item["sha256"] != old.get(name, {}).get("sha256")

    missing, review = [], []
    if not updated(CHANGELOG):
        missing.append(CHANGELOG)
    if old.keys() != new.keys() and not updated(FILE_MAP):
        missing.append(FILE_MAP)

    # Paths can identify review candidates, but cannot prove a change in user
    # behaviour, release scope or acceptance. Leave those decisions to the agent.
    product = ("src/", "src-tauri/", "frontend/src/", "web/", "macos/")
    agent = (
        "src/invoice_hub/mcp/",
        "src/invoice_hub/services/agent_",
        "src/invoice_hub/api/routes/agents.",
        "src/invoice_hub/platform/agent_pipe.",
        "frontend/src/components/Agent",
        "frontend/src/components/SettingsAgent",
        "frontend/src/stores/agents.",
        "docs/AGENT_ACCESS_DESIGN.md",
        "docs/architecture/rules/AGENT_ACCESS.md",
    )
    if any(p.startswith(product + agent) for p in changed):
        review.extend(
            [
                "IMPLEMENTATION_STATUS.md",
                "docs/USER_GUIDE.md",
                "docs/architecture/INTERFACES_AND_FLOWS.md",
            ]
        )
    if any(p.startswith(agent) for p in changed):
        review.extend(
            [
                "docs/AGENT_ACCESS_DESIGN.md",
                "docs/PRODUCT_BACKLOG.md",
                "docs/MIGRATION_GAP_CHECKLIST.md",
                "docs/architecture/rules/AGENT_ACCESS.md",
            ]
        )
    return missing, [name for name in review if not updated(name)]


def check_task(store, task, root):
    # Later checkpoints already include some edits. Compare to the first
    # snapshot so prior dirty files and partial handoffs cannot mask omissions.
    history = store.history(task)
    before = history[0]["state"]["snapshot"]
    if any(record["state"]["snapshot"]["workspace"] != str(root) for record in history):
        raise agent_handoff.HandoffError("任务工作树不一致，须先按交接记录核对原始差异。")
    if before["scope"] or not before["git"]:
        raise agent_handoff.HandoffError("缺少全仓库 Git 起点，请按实际任务范围逐项核对。")
    store.outside_workspace(root)
    after = agent_handoff.snapshot(root, [])
    return check_changes(before, after)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-root", default=agent_handoff.default_root())
    parser.add_argument("--project", required=True)
    parser.add_argument("--task", required=True)
    args = parser.parse_args(argv)
    try:
        store = agent_handoff.Store(args.state_root, args.project)
        missing, review = check_task(store, args.task, ROOT)
    except (agent_handoff.HandoffError, OSError, TimeoutExpired, KeyError, ValueError) as exc:
        parser.error(str(exc))
    if review:
        print("请按实际影响复核，未变化的页面无需改写", *review, sep="\n  ")
    if missing:
        print("本任务缺少文档更新", *missing, sep="\n  ")
        return 1
    print("未发现变更日志或文件地图漏改。仍须核对未发布条目、实际行为与验收范围。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
