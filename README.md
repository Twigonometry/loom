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
implementation, and review are fully implemented end-to-end, as is scoped
permission auto-accept for autonomous mode and interactive permission-prompt
handling for the `claude-code` executor (see [Autonomous mode](#autonomous-mode)
and [Interactive prompts](#interactive-prompts) below — the latter is
best-effort by nature, see its caveats). Autonomous *ticket generation*,
additional reviewer agent types (security/performance/docs), and pluggable
sandboxing are designed as extension points in the interfaces below but are
not implemented yet.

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
entry point, including the platform-appropriate PTY dependency
(`pywinpty` on Windows, `ptyprocess` elsewhere) used for interactive prompt
handling — see [Interactive prompts](#interactive-prompts).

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
useful for testing Loom itself) — either edit the file directly or run
`loom configure` for an interactive wizard with bracketed defaults:

```yaml
executor:
  provider: claude-code   # or: openai, ollama, vllm, mock
  model: opus
```

See [Executor examples](#executor-examples) below for worked Ollama/vLLM
configs. Then:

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

## Configuration (`.loom/config.yaml` + `.loom/config_secret.yaml`)

```yaml
executor:
  provider: mock          # mock | claude-code | openai | ollama | vllm
  model: null
  endpoint: null          # required for openai; optional for ollama/vllm (sensible localhost defaults)
  api_key: null
  auth_token: null        # claude-code only: ANTHROPIC_AUTH_TOKEN, distinct from api_key
autonomous:
  enabled: false           # scopes claude-code's permission mode — see Autonomous mode below.
                            # ticket auto-generation itself is not implemented yet
  max_generated_tickets: 20
  max_active_worktrees: 4
  max_parallel_agents: 4
  max_review_iterations: 3
  max_dependency_depth: 4
logging:
  log_executor_calls: true  # traces every executor call to .loom/logs/executor_calls.jsonl — see Debugging below
```

`api_key` and `auth_token` never actually get written into `config.yaml` — run
`loom configure` (see below) and they're saved to `.loom/config_secret.yaml`
instead, which `loom init` adds to `.gitignore` by default. Both files are
merged transparently at load time (`LoomConfig.load_from_repo`), so nothing
else needs to know the value came from a second file. If you hand-edit
config.yaml directly instead of using the wizard, put secrets in
`config_secret.yaml` yourself — anything you type into `config.yaml` is
exactly as committed as the rest of the file.

Optional `.loom/standards.md` is included in every Planner/Worker/Reviewer
prompt if present. Run `loom configure` for an interactive wizard instead of
hand-editing these files — it also only asks about fields relevant to
whichever `executor.provider` you pick (e.g. `auth_token` is skipped
entirely unless you chose `claude-code`). See `config_template.yml` for the
field list — that's the file to extend when adding new config options.

## Executor examples

**Claude Code against a local model server** (e.g. Ollama's
[Claude Code integration](https://docs.ollama.com/integrations/claude-code#manual-setup)):

```yaml
executor:
  provider: claude-code
  model: qwen3-coder
  endpoint: http://localhost:11434     # -> ANTHROPIC_BASE_URL
  auth_token: ollama                    # -> ANTHROPIC_AUTH_TOKEN (dummy value Ollama accepts)
```

`model` here sets both the `--model` CLI flag *and* `ANTHROPIC_MODEL`. Against
a custom `endpoint`, `--model` alone isn't enough — Claude Code validates it
against Anthropic's own known model catalog and silently falls back to its
internal default for a name it doesn't recognize (you'll see it try to use
something like `claude-opus-4-...` instead of your model, with no obvious
error pointing at why). `ANTHROPIC_MODEL` is the actual passthrough that
reaches a custom endpoint, the same env-var mechanism as `endpoint`/
`auth_token`/`api_key` above.

**Ollama directly** (no Claude Code CLI involved — Loom talks to Ollama's
OpenAI-compatible chat endpoint and applies file edits itself via
SEARCH/REPLACE blocks):

```yaml
executor:
  provider: ollama
  model: qwen3-coder
  endpoint: http://localhost:11434/v1   # optional — this is the default
```

**vLLM**, same shape:

```yaml
executor:
  provider: vllm
  model: Qwen/Qwen2.5-Coder-7B-Instruct
  endpoint: http://localhost:8000/v1    # optional — this is the default
```

The `ollama`/`vllm`/generic `openai` executors can't edit files natively the
way the `claude` CLI does, so Loom asks the model to express changes as
fenced SEARCH/REPLACE (or CREATE, for new files) blocks and applies them
itself — see `executors/file_edit.py`. This is noticeably less reliable
than a real coding-agent CLI; expect more `Blocked` tickets on complex changes.

## Autonomous mode

Setting `autonomous.enabled: true` only affects the `claude-code` executor
today. When enabled, before each `implement`/`fix` call Loom writes a
translated `.claude/settings.json` into the ticket's worktree and runs
`claude` with `--permission-mode acceptEdits`, so it can proceed without
stopping for a prompt on the specific edits/commands you've allow-listed —
not a blanket permission bypass. `plan`/`review` are unaffected (they don't
edit files).

The allow/deny lists live in `.loom/permissions.yaml` (created by `loom init`,
editable any time) in a simplified shape Loom translates into Claude's own
`Edit(...)`/`Bash(...)`/`WebFetch(...)` pattern syntax:

```yaml
allow:
  edit: ['**/*.py', '**/*.js', ...]      # file globs Claude may edit without asking
  bash: ['git status', 'npm test', ...]   # commands Claude may run without asking
deny:
  bash: ['rm -rf *', 'git push *', ...]    # always blocked, even in autonomous mode
  web_fetch: ['domain:*']                   # blocked by default
```

Everything not explicitly allowed still falls back to Claude Code's normal
`acceptEdits` behavior (i.e. edits are accepted, but anything matching a
`deny` pattern is blocked outright). Ticket *auto-generation* — agents
creating new tickets from discovered work — is a separate, unimplemented
piece of autonomous mode; enabling it here does not turn that on.

## Debugging & observability

Every `plan`/`implement`/`review`/`fix` call — whichever executor is
configured — is traced to `.loom/logs/executor_calls.jsonl`: prompt, raw
output, duration, and status, one JSON object per line. This is on by
default (`logging.log_executor_calls: true`) precisely because a parsing
failure (`MissingStructuredOutput`, `EditApplyError`) is otherwise
undiagnosable after the fact — the exception message itself also now
includes a bounded preview of the raw output that failed to parse, so most
of the time you won't even need to open the log.

```json
{"name": "ClaudeCodeExecutor.plan", "start_time": "2026-...", "duration_s": 4.2,
 "status": "OK", "attributes": {"ticket_id": 3, "verb": "plan", "executor": "ClaudeCodeExecutor"},
 "inputs": {"prompt": "..."}, "outputs": {"raw_output": "..."}, "error": null}
```

The schema (`name`/`start_time`/`duration_s`/`status`/`inputs`/`outputs`/
`attributes`/`error`) deliberately mirrors OpenTelemetry/MLflow span
conventions closely enough that importing it into a real tracing tool later
wouldn't need much translation — without pulling in a tracing platform (or
its server/dependency footprint) as a dependency today.

Set `logging.log_executor_calls: false` (or run `loom plan`/`loom work
--no-log`) for a run whose prompts/outputs you don't want persisted — e.g.
sensitive repo content. `--log`/`--no-log` overrides the config for just
that invocation.

**Failures are diagnosed in priority order, not parsed blindly.** If the
`claude` process itself fails (bad auth, unknown model, network error — a
non-zero exit code) `plan`/`review`/`implement`/`fix` raise
`ExecutorProcessError` with the exit code and `stderr` *before* ever
attempting to parse the output as YAML/edit blocks — a failed call used to
look just like malformed output and surface a confusing
`MissingStructuredOutput` instead of the real problem. On the terminal you
get a one-line, plain-language summary instead of a raw exception dump
(`loom plan: the executor process failed (exit code 1): ...`); the full
detail is always in `executor_calls.jsonl` when logging is on.

## Interactive prompts

Plain `claude -p` (print/non-interactive mode) has no TTY, so if it ever
hits a permission prompt it can't resolve on its own — "Allow this edit?",
"Do you trust this folder?" — it just blocks forever. To fix that, the
`claude-code` executor's `implement`/`fix` calls run through a real
pseudo-terminal (`executors/pty_session.py`, pywinpty on Windows /
ptyprocess elsewhere) instead of a plain subprocess pipe. If a prompt shows
up, Loom detects it and resolves it one of two ways:

- **Autonomous mode**: checked against `.loom/permissions.yaml`'s allow-list
  first (same lists used for the `.claude/settings.json` scoping above) —
  matched prompts are answered automatically without asking anyone.
- **Anything else**: the ticket's status becomes `AwaitingInput`, visible in
  `loom status` and highlighted (⏳) in `loom dashboard`. Answer it with
  `loom answer <ticket_id> <response>` from another terminal, or through the
  dashboard's input box — `loom work` itself is busy running its own async
  loop and can't prompt you directly.

Under the hood this is a file-based mailbox
(`.loom/state/sessions/<ticket_id>/{prompt,answer}.json`), the same "files
are the persistence layer" approach used for `.loom/state/scheduler.json` —
it works whether `loom work` and whoever answers are in the same terminal
or different ones.

**This is best-effort, not a stable contract.** Claude Code's interactive
prompt UI isn't documented and can change between versions. Detection is
regex + an idle-time heuristic (`.loom/prompt_patterns.yaml`, created by
`loom init` and tunable if the defaults stop matching), not a real parser.
If a prompt goes undetected, the ticket just hangs the way plain `-p` mode
always did — this reduces that risk, it doesn't eliminate it.

## Repository layout Loom creates

```
.loom/
  config.yaml
  config_secret.yaml       # api_key/auth_token — gitignored by default, see Configuration above
  standards.md
  permissions.yaml       # autonomous-mode allow/deny lists (see Autonomous mode above)
  prompt_patterns.yaml    # interactive-prompt detection patterns (see Interactive prompts above)
  tickets/        # one <id>.md per ticket — frontmatter + Markdown body
  suggestions/     # reserved for conservative-mode ticket suggestions
  reviews/         # reserved for persisted review records
  state/           # scheduler.json — current queue/worktree snapshot
    sessions/<id>/   # prompt.json / answer.json mailbox for interactive prompts
  logs/            # events.log — JSONL activity log
.worktrees/
  ticket-<id>/     # one git worktree per ticket, on branch ticket/<id>-<slug>
```

Loom never writes outside `.loom/` and `.worktrees/`.

## Package structure

```
src/loom/
  config.py               # LoomConfig / ExecutorConfig / AutonomousConfig (pydantic)
  config_template.py       # loads config_template.yml for `loom configure`
  config_template.yml       # field descriptors the configure wizard walks
  permissions.py             # .loom/permissions.yaml <-> .claude/settings.json translation
  init.py                  # `loom init` scaffolding
  cli.py                   # Typer app: init/new/plan/work/status/dashboard/configure/answer
  tickets/
    model.py                # Ticket, Status (includes AwaitingInput)
    store.py                 # TicketStore: CRUD over .loom/tickets/*.md
  git/
    workspace.py             # GitWorkspace: allow-listed git subprocess calls only
  executors/
    base.py                  # Executor protocol (plan/implement/review/fix)
    mock.py                  # deterministic executor used by the test suite
    claude_code.py            # shells out to `claude -p`, ANTHROPIC_* env passthrough
    pty_session.py             # cross-platform PTY wrapper (pywinpty / ptyprocess)
    interactive_session.py      # PromptDetector + InteractiveSession: detect/resolve prompts
    openai_compatible.py       # generic OpenAI-compatible executor: generate/list_models/health
    ollama.py                  # OllamaExecutor: native /api/tags, /api/version routes
    vllm.py                     # VLLMExecutor: dedicated /health route
    file_edit.py                 # SEARCH/REPLACE + CREATE block parsing/application
    logging_executor.py           # wraps any Executor, traces calls to executor_calls.jsonl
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
    mailbox.py                   # prompt/answer file protocol shared with DashboardAPI
  dashboard/
    api.py                     # DashboardAPI: read-mostly facade + submit_answer()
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

Tests run against `MockExecutor` and real (temporary) git repos — no
network access or real LLM/`claude` binary required. `GitWorkspace` tests
are the only ones that shell out to a real `git`; executor HTTP/subprocess
calls are mocked at the `httpx`/`asyncio.create_subprocess_exec` boundary,
and `InteractiveSession` is tested against a fake in-memory PTY (no real
process spawned) — see `tests/test_interactive_session.py`.

## Known limitations

- `loom work` is a single drain-the-queue pass, not a daemon.
- The `openai`/`ollama`/`vllm` executors' implement/fix relies on the model
  correctly emitting SEARCH/REPLACE blocks (see Executor examples above) —
  noticeably less reliable than a real coding-agent CLI, and it'll raise
  (not silently skip) if the model's output doesn't parse or a SEARCH block
  doesn't match exactly once.
- Interactive prompt detection (see Interactive prompts above) is a
  best-effort heuristic against an undocumented UI, not a stable contract —
  an unrecognized prompt hangs the ticket the same way plain `-p` mode
  always did.
- Autonomous *ticket generation*, extra reviewer agent types, and pluggable
  sandboxing are not implemented yet (config validates the fields; behavior
  is a documented gap). Scoped permission auto-accept and interactive
  prompt handling *are* implemented — see the sections above.
