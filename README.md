# Loom

Loom is a local-first orchestration framework for running multiple AI coding
agents against a Git repository. It is not a coding agent itself — it
provides the ticket management, Git worktree isolation, scheduling, and
review workflow around an existing coding agent (Claude Code, or any
OpenAI-compatible model endpoint).

Everything runs locally. No GitHub, GitLab, or cloud service is required —
the only external dependency is whichever executor backend you configure.

Loom was built using spec-driven development with Claude. See the original spec at SPEC.md.

## Status

This is a working MVP, not the full spec. Conservative-mode planning,
implementation, and review are fully implemented end-to-end. Autonomous
ticket generation, additional reviewer agent types (security/performance/docs),
and pluggable sandboxing are designed as extension points in the interfaces
below but are not implemented yet.

## Install

**As an end-user CLI tool**, install Loom globally with [pipx](https://pipx.pypa.io/)
so it's available on your PATH without touching any project's own virtualenv:

```bash
pipx install .          # from a checkout of this repo
# or, once published: pipx install loom
```

Use `pipx install -e .` instead if you want a global `loom` command that
tracks a local checkout you're editing.

**For developing Loom itself**, use a local venv instead:

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"   # Windows
# or: .venv/bin/pip install -e ".[dev]"  # macOS/Linux
```

Either way this installs the `loom` command via the project's console-script
entry point.

## Quick start

```bash
cd your-repo            # any existing git repository
loom init                # scaffolds .loom/ and .worktrees/
```

If `your-repo` isn't a git repository yet, `loom init` will offer to run
`git init` for you. It'll also offer to add the folders it creates that
don't belong in version control (`.worktrees/`, `.loom/state/`,
`.loom/logs/`) to `.gitignore` — tickets, config, and standards stay tracked.

Set an executor in `.loom/config.yaml` (defaults to `mock`, which is only
useful for testing Loom itself):

```yaml
executor:
  provider: claude-code   # or: openai, mock
  model: opus
```

Then:

```bash
loom plan spec.md         # Planner turns a spec into dependency-aware tickets
loom work                  # Scheduler implements + reviews every ready ticket
loom status                # plain-text queue/worktree/review summary
loom dashboard              # live Textual TUI over the same data
```

`loom work` drains the current queue and exits — it does not run as a daemon.
Re-run it after adding or approving more tickets.

## What `loom work` actually does

For each `Ready` ticket whose dependencies are `Done`:

1. Creates an isolated worktree at `.worktrees/ticket-<id>` on a new
   `ticket/<id>-<slug>` branch.
2. Runs the Worker agent, which calls the configured executor to implement
   the ticket, then commits the result.
3. Runs the Reviewer agent against the diff. On `PASS` the ticket becomes
   `Done`. On `CHANGES REQUESTED`, the Worker applies a fix and it's
   reviewed again, up to `autonomous.max_review_iterations` times before the
   ticket is marked `Blocked` for a human to look at.

Concurrency is capped by `autonomous.max_parallel_agents` and
`autonomous.max_active_worktrees`. Nothing is pushed, force-pushed, or
merged automatically — inspect the resulting branches yourself and merge
when ready.

## Configuration (`.loom/config.yaml`)

```yaml
executor:
  provider: mock          # mock | claude-code | openai
  model: null
  endpoint: null          # required for provider: openai
  api_key: null
autonomous:
  enabled: false           # ticket auto-generation is not implemented yet
  max_generated_tickets: 20
  max_active_worktrees: 4
  max_parallel_agents: 4
  max_review_iterations: 3
  max_dependency_depth: 4
```

Optional `.loom/standards.md` is included in every Planner/Worker/Reviewer
prompt if present.

## Repository layout Loom creates

```
.loom/
  config.yaml
  standards.md
  tickets/        # one <id>.md per ticket — frontmatter + Markdown body
  suggestions/     # reserved for conservative-mode ticket suggestions
  reviews/         # reserved for persisted review records
  state/           # scheduler.json — current queue/worktree snapshot
  logs/            # events.log — JSONL activity log
.worktrees/
  ticket-<id>/     # one git worktree per ticket, on branch ticket/<id>-<slug>
```

Loom never writes outside `.loom/` and `.worktrees/`.

## Package structure

```
src/loom/
  config.py               # LoomConfig / ExecutorConfig / AutonomousConfig (pydantic)
  init.py                  # `loom init` scaffolding
  cli.py                   # Typer app: init/new/plan/work/status/dashboard
  tickets/
    model.py                # Ticket, Status
    store.py                 # TicketStore: CRUD over .loom/tickets/*.md
  git/
    workspace.py             # GitWorkspace: allow-listed git subprocess calls only
  executors/
    base.py                  # Executor protocol (plan/implement/review/fix)
    mock.py                  # deterministic executor used by the test suite
    claude_code.py            # shells out to `claude -p`
    openai_compatible.py       # talks to any OpenAI-compatible chat endpoint
    registry.py                # provider name -> Executor instance
  prompts/
    engine.py                 # renders templates/*.md via {{TOKEN}} substitution
    templates/
  agents/
    planner.py, worker.py, reviewer.py   # one verb each, MockExecutor-testable
  scheduler/
    scheduler.py               # async loop driving tickets through the pipeline
    events.py                   # EventBus, JSONL log
    state.py                    # .loom/state/scheduler.json read/write
  dashboard/
    api.py                     # DashboardAPI: read-only facade over store/state/logs
    tui.py                       # Textual app, consumes only DashboardAPI
```

## Planned: Codex executor

A `CodexExecutor` implementing the same `Executor` protocol — shelling out
to OpenAI's `codex` CLI analogously to `ClaudeCodeExecutor`, with its own
`OPENAI_API_KEY`/`CODEX_HOME` env wiring — is on the roadmap but not yet
implemented. It needs the same kind of headless-mode/permission-flag
research spike done for the `claude` CLI before real implementation.

Each layer depends only on the interface below it — agents depend on the
`Executor` protocol and `GitWorkspace`, never a concrete executor; the
scheduler depends on agents, never `Executor` directly; the CLI and TUI
depend only on `DashboardAPI`. Swapping in a new executor or a future web
frontend shouldn't require touching orchestration logic.

## Testing

```bash
pytest
```

47 tests, all against `MockExecutor` and real (temporary) git repos — no
network access or real LLM/`claude` binary required. `GitWorkspace` tests
are the only ones that shell out to a real `git`.

## Known limitations

- `loom work` is a single drain-the-queue pass, not a daemon.
- The `openai` executor's implement/fix is a single chat-completion call
  with no local file-editing loop — it's a much weaker worker than a real
  coding-agent CLI.
- Autonomous mode, extra reviewer agent types, and sandboxing backends are
  not implemented (config validates the fields; behavior is a documented gap).
