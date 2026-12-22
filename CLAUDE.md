# CLAUDE.md

Read [AGENTS.md](AGENTS.md) in full before analysis, edits, tests, or conclusions. It contains the common project boundaries, Git/authorization rules, verification requirements, and closeout workflow for every coding agent.

## Shared task checkpoints

Follow [the neutral handoff protocol](docs/AGENT_HANDOFF.md). Use a ticket or registered thread link/ID with `resume --ref`. Read the short summary once; expand omitted constraints via `show --section` before acting. Claim verifies live files. Do not poll or resend full history; save meaningful changes only, preferably `release --input` in one write. Keep state and model audit logs outside the repository; permissions do not transfer with a link.

## Read only the relevant feature rules

1. Follow the [start checklist](docs/architecture/AGENT_TASK_MAP.md#task-start). Verify the worktree, branch, HEAD, existing changes, and unfinished documentation before resuming work.
2. Use the [task quick lookup](docs/architecture/AGENT_TASK_MAP.md#quick-lookup) to match the symptom or change. Read every matched rule page in `docs/architecture/rules/` in full, then its linked task row for code entry points, dependencies, and minimum acceptance.
3. For architecture, cross-module, data-flow, startup, monitor, and release tasks, also read [the architecture entry](docs/DEVELOPMENT_ARCHITECTURE.md). Follow its relevant maps and the additional truth documents required by AGENTS.md.
4. Before Git mutations, read [the Git operation rules](docs/GIT_BRANCH_WORKTREE_FORK_GUIDE.md#git-rules). User instructions about the current task remain authoritative; examples do not authorize a push, merge, or external operation.

## Architecture quick lookup

| Map | Answers |
|---|---|
| `docs/architecture/AGENT_TASK_MAP.md` | task → first-read sections, entry symbols, linkage, minimum test and acceptance |
| `docs/architecture/FILE_MAP.md` | what every file is responsible for and its neighbours |
| `docs/architecture/INTERFACES_AND_FLOWS.md` | page routes, HTTP API table, error model, SSE, runtime sequences |
| `docs/architecture/DATA_AND_ALGORITHMS.md` | truth hierarchy, models, SQLite schema, projection fields, formulas, rounding |
| `docs/architecture/COMMENT_RATIONALE_MAP.md` | non-obvious invariants, compatibility reasons, failure guards, guarding tests |
| `docs/DEVELOPMENT_ARCHITECTURE.md` | the entry point that binds those appendices to the current implementation |

Search by symptom, symbol, or path with `rg -n '<keyword>' docs/architecture/`; open the matched rule section and source/tests before making a conclusion.

Check [implementation status](IMPLEMENTATION_STATUS.md) for the actual scope of each feature. Use [tax rules](docs/architecture/rules/TAX_WORKBENCH.md) to distinguish the B8 manual estimates from the proposed policy engine.

## Maintenance

Before marking a changed task complete or replying, follow the [closeout checklist](docs/architecture/AGENT_TASK_MAP.md#task-closeout). Update the changelog and affected documents, check for omissions and run the applicable tests. Record unfinished items privately when handing off. A closed window cannot perform this work. Read-only questions need no edits.

Keep global rules in AGENTS.md and feature constraints in their scoped rule pages. Update the GitHub README only for a directly related major product update or an explicit user request.
