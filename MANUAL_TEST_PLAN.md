# Loom Manual Test Plan

The automated suite (`pytest`, 126 tests) covers unit-level behavior against
`MockExecutor` and mocked HTTP/subprocess boundaries. This checklist is for
exercising the parts that only matter with a real terminal, a real `claude`
binary, and/or a real local model server — none of which the automated suite
touches. Work through it top to bottom in a scratch git repo; don't use a
repo you care about, since `loom work` creates real branches/worktrees/commits.

Check off `[x]` as you go. Note the failure next to any unchecked box rather
than deleting it, so gaps are visible.

## 0. Setup

- [ ] `pipx install .` from a checkout succeeds and `loom --help` works from
      a fresh shell (not just inside the repo's venv)
- [ ] `pipx install -e .` (editable) picks up a subsequent source edit
      without reinstalling
- [ ] `python -m venv .venv && pip install -e ".[dev]"` still works for the
      dev workflow, and `pytest` passes clean (126 tests)

## 1. `loom init`

In an empty, non-git directory:

- [ ] `loom init` prompts *"...is not a git repository. Run 'git init' here?"*
- [ ] Declining (`n`) exits non-zero and creates nothing (`.loom/` absent)
- [ ] Accepting (`y`) runs `git init`, then scaffolds `.loom/{tickets,
      suggestions,reviews,prompts,agents,logs,state}`, `.loom/config.yaml`,
      `.loom/standards.md`, `.loom/permissions.yaml`,
      `.loom/prompt_patterns.yaml`, and `.worktrees/`

In an existing git repo:

- [ ] `loom init` skips the git-init prompt entirely
- [ ] Prompts *"Add .worktrees/, .loom/state/, and .loom/logs/ to
      .gitignore?"*
- [ ] Declining leaves `.gitignore` untouched (or absent)
- [ ] Accepting creates/appends `.gitignore` with exactly those three entries
- [ ] Re-running `loom init` is idempotent — reports "already initialized",
      doesn't duplicate `.gitignore` entries on a second accept

## 2. `loom configure`

- [ ] Every prompt shows the current/default value in `[brackets]`
- [ ] `executor.provider` only accepts one of the listed choices (typing
      garbage re-prompts or errors, doesn't silently accept)
- [ ] Leaving an optional field (`model`, `endpoint`, `api_key`,
      `auth_token`) blank keeps it `null` in the saved YAML
- [ ] The `api_key`/`auth_token` prompts don't echo input in a real
      interactive terminal (only skip masking when input is piped)
- [ ] Re-running `loom configure` after a first pass shows the *previous*
      answers as the new defaults, not the template defaults
- [ ] Resulting `.loom/config.yaml` is valid and `loom plan`/`loom work`
      load it without error

## 3. Tickets end-to-end with `mock` (regression baseline)

- [ ] `loom plan spec.md` (any short spec) creates tickets under
      `.loom/tickets/`, printed with correct `depends_on` info
- [ ] `loom work` drains the queue: worktrees appear under `.worktrees/`,
      branches follow `ticket/<id>-<slug>`, tickets end `Done`
- [ ] `loom status` reflects ticket states, active worktrees, and any
      pending suggestions
- [ ] `loom dashboard` opens, shows the same tickets, `q` quits cleanly

## 4. Executors — real backends

Needs at least one of: the real `claude` CLI on PATH, a local Ollama
server, or a local vLLM server. Skip sections you can't reach and note it.

### 4a. `claude-code` (real Anthropic API)
- [ ] `executor: {provider: claude-code, model: <model>}`, run `loom work`
      on a trivial ticket (e.g. "add a hello() function") — implementation
      actually lands as a real commit in the ticket's worktree
- [ ] Review cycle runs and reaches `Done` or `Blocked` sensibly

### 4b. `claude-code` via a local Ollama server
- [ ] `executor: {provider: claude-code, model: <ollama-model>, endpoint:
      http://localhost:11434, auth_token: ollama}`
- [ ] Confirm via `loom work`'s behavior (or a debugger/log) that
      `ANTHROPIC_BASE_URL`/`ANTHROPIC_AUTH_TOKEN` actually reach the `claude`
      subprocess's environment — easiest check: point `endpoint` at a
      *wrong* port and confirm the run fails fast (proves it's not silently
      falling back to the real Anthropic API)

### 4c. `ollama` directly
- [ ] `executor: {provider: ollama, model: <model>}` (endpoint defaults to
      `http://localhost:11434/v1`)
- [ ] `loom work` on a trivial ticket produces a SEARCH/REPLACE-driven edit
      that's actually applied and committed
- [ ] Give it a ticket description an average local model will *garble* the
      format on — confirm the run raises a clear error (unparseable output
      or SEARCH-block-not-found) rather than silently no-op'ing

### 4d. `vllm` directly
- [ ] Same as 4c against a vLLM server, `endpoint` defaulting to
      `http://localhost:8000/v1`

### 4e. Generic `openai` provider
- [ ] Point at any other OpenAI-compatible endpoint you have access to
      (LM Studio, llama.cpp server, etc.) with explicit `endpoint`/`model` —
      confirm it requires both (omit one, confirm it errors instead of
      silently defaulting)

## 5. Autonomous mode (Phase 4 — permission scoping)

Requires the real `claude` CLI.

- [ ] Edit `.loom/permissions.yaml`: remove a file glob (e.g. delete
      `**/*.py`) or a bash command you expect the run to need
- [ ] Set `autonomous.enabled: true`, run `loom work` on a ticket that edits
      a `.py` file
- [ ] Inspect the ticket's worktree: `.claude/settings.json` exists and
      matches the translated allow/deny lists from `permissions.yaml`
- [ ] With the glob removed, confirm Claude actually stops to ask about that
      specific file (i.e. the allow-list is real, not decorative)
- [ ] Put the glob back, confirm the same edit now proceeds without a prompt
- [ ] Try a deny-listed action (e.g. something matching `rm -rf *`) and
      confirm it's blocked even in autonomous mode

## 6. Interactive prompt handling (Phase 5 — the least-verified part)

**This is the part that was built without ever being run against a real
`claude` binary or a real terminal — treat every box here as genuinely
unverified until you check it.**

- [ ] `autonomous.enabled: false`, run `loom work` on a ticket you know will
      hit a real permission prompt (e.g. editing a file for the first time
      in a fresh worktree with no prior trust). Confirm:
  - [ ] The process does **not** hang forever the way plain `-p` mode would
  - [ ] `loom status` shows the ticket as `AwaitingInput`, with the prompt
        text printed
  - [ ] `loom dashboard` shows the ⏳ marker on that row, and selecting the
        row shows the prompt text in the panel below the table
- [ ] Answer it via `loom answer <ticket_id> "<response>"` from a second
      terminal — confirm `loom work` picks it up, forwards it to the
      process, and the ticket resumes (leaves `AwaitingInput`)
- [ ] Answer a different prompt via the dashboard's input box instead (type
      + Enter) — same expected outcome
- [ ] `loom answer <ticket_id> "..."` on a ticket with **no** pending prompt
      exits with an error, doesn't hang or silently succeed
- [ ] With `autonomous.enabled: true` and a prompt matching the allow-list:
      confirm it's auto-resolved (never reaches `AwaitingInput`) — check
      `.loom/state/sessions/<ticket_id>/prompt.json` is never created for it
- [ ] With `autonomous.enabled: true` but a prompt *not* on the allow-list
      (e.g. mention a file type not in `permissions.yaml`): confirm it
      *does* escalate to `AwaitingInput` rather than silently blocking or
      silently approving
- [ ] Deliberately trigger a prompt whose wording doesn't match any pattern
      in `.loom/prompt_patterns.yaml` (or edit the file to break a pattern)
      — confirm the *expected* failure mode: the ticket hangs the way plain
      `-p` mode always did (this is the documented, known fragility — the
      point is to confirm it fails openly, not corrupt state)
- [ ] Add a custom pattern to `.loom/prompt_patterns.yaml` for wording the
      defaults miss, confirm detection starts working for it without a
      code change

## 7. Concurrency & limits (real backend recommended, mock acceptable)

- [ ] Plan 3+ tickets with a dependency chain (`depends_on`), confirm
      dependents don't start until their dependency reaches `Done`
- [ ] Set `autonomous.max_parallel_agents: 1`, confirm tickets process
      strictly one at a time (check timestamps/log ordering)
- [ ] Set `autonomous.max_review_iterations: 1` against a backend/ticket
      combo likely to get `CHANGES REQUESTED`, confirm it lands on
      `Blocked` after exactly one fix attempt rather than looping

## 8. Regressions to spot-check after any future change here

- [ ] `.loom/` (not `.ai/`) is used everywhere — check nothing writes to a
      stray `.ai/`
- [ ] `loom work` (not `loom run`) is the only spelling in README/CLI/`--help`
- [ ] `plan`/`review` never write a `.claude/settings.json` or spawn a PTY
      (only `implement`/`fix` should)
- [ ] Nothing Loom does ever calls `git push`, `git branch -D`, or
      `git reset --hard` — grep `git/workspace.py`'s allow-list if unsure
