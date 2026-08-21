"""Loom CLI: init/new/plan/work/status/dashboard/configure."""

from __future__ import annotations

import asyncio
import functools
import os
import subprocess
import sys
from pathlib import Path

import click
import httpx
import typer
import yaml

from loom.agents.planner import Planner
from loom.agents.reviewer import Reviewer
from loom.agents.worker import Worker
from loom.config import LoomConfig, deep_merge
from loom.config_template import get_nested, load_descriptors, set_nested
from loom.dashboard.api import DashboardAPI
from loom.executors.base import ExecutorProcessError
from loom.executors.file_edit import EditApplyError
from loom.executors.parsing import MissingStructuredOutput
from loom.executors.registry import build_executor
from loom.git.workspace import GitWorkspace
from loom.init import DEFAULT_GITIGNORE_ENTRIES, NotAGitRepository, ensure_gitignore_entries, init_repo
from loom.prompts.engine import PromptEngine
from loom.scheduler.events import EventBus
from loom.scheduler.scheduler import Scheduler
from loom.tickets.model import Status, Ticket
from loom.tickets.store import TicketStore

app = typer.Typer(help="Loom: local-first multi-agent development orchestration.")


def _repo_root() -> Path:
    return Path.cwd()


def _require_loom_dir(repo_root: Path) -> Path:
    loom_dir = repo_root / ".loom"
    if not loom_dir.exists():
        typer.secho(
            "No .loom/ directory found. Run 'loom init' first.", fg=typer.colors.RED
        )
        raise typer.Exit(code=1)
    return loom_dir


_LOG_HINT = (
    "Check .loom/logs/executor_calls.jsonl for the raw output "
    "(or re-run with --log if you turned logging off)."
)


def _friendly_error_message(exc: Exception, command: str) -> str:
    """Known failure modes get a plain-language summary instead of a raw
    exception dump. The full detail — including the raw model output — is
    already captured in .loom/logs/executor_calls.jsonl by LoggingExecutor
    whenever the failure comes from an executor call (logging is on by
    default), so the message here just needs to say what happened and
    where to look, not repeat the whole payload. Anything not recognized
    falls back to the raw type + message, since that's the best
    information available for a case we haven't seen before."""
    if isinstance(exc, ExecutorProcessError):
        detail = exc.stderr.strip() or str(exc)
        return f"loom {command}: the executor process failed (exit code {exc.returncode}): {detail}"
    if isinstance(exc, MissingStructuredOutput):
        return f"loom {command} did not get a response in the expected format. {_LOG_HINT}"
    if isinstance(exc, EditApplyError):
        return f"loom {command}: the model's file-edit response couldn't be applied. {_LOG_HINT}"
    if isinstance(exc, httpx.HTTPStatusError):
        return (
            f"loom {command}: the model endpoint returned an error "
            f"({exc.response.status_code} {exc.response.reason_phrase}). {_LOG_HINT}"
        )
    if isinstance(exc, httpx.RequestError):
        return f"loom {command}: could not reach the model endpoint. Is it running?"
    return f"{type(exc).__name__}: {exc}"


def _handle_errors(func):
    """Every command gets this: an unhandled exception anywhere in the call
    stack (bad YAML, a missing binary, a malformed model response, a git
    failure...) prints a clean, interpreted message and exits 1 instead of
    dumping a raw Python traceback on the user. typer.Exit (deliberate,
    already-handled exits like _require_loom_dir's) and Ctrl-C pass through
    un-mangled."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (typer.Exit, click.exceptions.Exit):
            raise
        except KeyboardInterrupt:
            typer.echo()
            typer.secho("Interrupted.", fg=typer.colors.YELLOW)
            raise typer.Exit(code=130)
        except Exception as exc:
            typer.secho(_friendly_error_message(exc, func.__name__), fg=typer.colors.RED)
            raise typer.Exit(code=1)

    return wrapper


@app.command()
@_handle_errors
def init() -> None:
    """Initialize Loom in the current git repository."""
    repo_root = _repo_root()
    try:
        created = init_repo(repo_root)
    except NotAGitRepository:
        if not typer.confirm(
            f"{repo_root} is not a git repository. Run 'git init' here?"
        ):
            typer.secho("Aborted — 'loom init' requires a git repository.", fg=typer.colors.RED)
            raise typer.Exit(code=1)
        subprocess.run(["git", "init"], cwd=repo_root, check=True)
        created = init_repo(repo_root)

    if not created:
        typer.echo("Loom is already initialized here.")
        return
    typer.secho("Initialized Loom:", fg=typer.colors.GREEN)
    for path in created:
        typer.echo(f"  created {path.relative_to(repo_root)}")

    if typer.confirm(
        "Add .worktrees/, .loom/state/, and .loom/logs/ to .gitignore?"
    ):
        added = ensure_gitignore_entries(repo_root, DEFAULT_GITIGNORE_ENTRIES)
        if added:
            typer.secho("Updated .gitignore:", fg=typer.colors.GREEN)
            for entry in added:
                typer.echo(f"  {entry}")
        else:
            typer.echo(".gitignore already covers these paths.")


@app.command()
@_handle_errors
def configure() -> None:
    """Interactively edit .loom/config.yaml (and .loom/config_secret.yaml
    for secret fields like API keys — gitignored by default)."""
    repo_root = _repo_root()
    loom_dir = _require_loom_dir(repo_root)
    config_path = loom_dir / "config.yaml"
    secret_path = loom_dir / "config_secret.yaml"

    existing_data = LoomConfig.load_from_repo(repo_root).model_dump()

    answers: dict = {}
    secret_answers: dict = {}
    provider_answer = None

    for descriptor in load_descriptors():
        path = descriptor["path"]

        when_provider = descriptor.get("when_provider")
        if when_provider and provider_answer not in when_provider:
            continue

        current = get_nested(existing_data, path)
        default = current if current is not None else descriptor.get("default")
        field_type = descriptor.get("type", "str")
        prompt_text = descriptor.get("prompt", path)

        if field_type == "bool":
            value = typer.prompt(prompt_text, default=bool(default), show_default=True, type=bool)
        elif field_type == "int":
            value = typer.prompt(prompt_text, default=int(default), show_default=True, type=int)
        else:
            click_type = click.Choice(descriptor["choices"]) if "choices" in descriptor else str
            display_default = default if default is not None else ""
            # getpass (behind hide_input=True) reads the controlling terminal
            # directly, bypassing redirected stdin — only mask input when
            # stdin is an actual interactive terminal, else it hangs forever
            # on piped/scripted input.
            hide_input = descriptor.get("secret", False) and sys.stdin.isatty()
            raw = typer.prompt(
                prompt_text,
                default=display_default,
                show_default=True,
                type=click_type,
                hide_input=hide_input,
            )
            value = raw if raw != "" else None

        if path == "executor.provider":
            provider_answer = value

        set_nested(secret_answers if descriptor.get("secret") else answers, path, value)

    # Validate the full picture (secrets included) before writing anything,
    # but only ever persist secret values into the gitignored file — never
    # into .loom/config.yaml.
    LoomConfig.model_validate(deep_merge(answers, secret_answers))

    config_path.write_text(yaml.safe_dump(answers, sort_keys=False), encoding="utf-8")
    typer.secho(f"Saved {config_path.relative_to(repo_root)}", fg=typer.colors.GREEN)

    if secret_answers:
        secret_path.write_text(yaml.safe_dump(secret_answers, sort_keys=False), encoding="utf-8")
        typer.secho(f"Saved {secret_path.relative_to(repo_root)} (gitignored)", fg=typer.colors.GREEN)


@app.command()
@_handle_errors
def new(file: Path = typer.Argument(None, help="Pre-written ticket file to ingest.")) -> None:
    """Create a new ticket."""
    repo_root = _repo_root()
    loom_dir = _require_loom_dir(repo_root)
    store = TicketStore(loom_dir / "tickets")

    if file is not None:
        ticket = Ticket.from_markdown(file.read_text(encoding="utf-8"))
        store.save(ticket)
        typer.secho(f"Ingested ticket #{ticket.id}: {ticket.title}", fg=typer.colors.GREEN)
        return

    ticket = Ticket(
        id=store.next_id(),
        title="New ticket",
        status=Status.BACKLOG,
        sections={
            "Description": "",
            "Acceptance Criteria": "",
            "Constraints": "",
            "Notes": "",
        },
    )
    store.save(ticket)
    path = store.path_for(ticket.id)

    editor = os.environ.get("EDITOR")
    if editor:
        subprocess.run([editor, str(path)])
    else:
        typer.echo(f"Created {path.relative_to(repo_root)} — edit it, then set status to Ready.")


def _log_path_for_run(loom_dir: Path, config: LoomConfig, log: bool | None) -> Path | None:
    """`--log`/`--no-log` overrides config.logging.log_executor_calls for
    just this invocation — useful for a run whose prompts/outputs you don't
    want persisted to .loom/logs/executor_calls.jsonl (e.g. sensitive repo
    content), without changing the config for every future run."""
    should_log = config.logging.log_executor_calls if log is None else log
    return (loom_dir / "logs" / "executor_calls.jsonl") if should_log else None


@app.command()
@_handle_errors
def plan(
    spec_file: Path,
    log: bool | None = typer.Option(
        None, "--log/--no-log", help="Override logging.log_executor_calls for this run."
    ),
) -> None:
    """Plan tickets from a specification file."""
    repo_root = _repo_root()
    loom_dir = _require_loom_dir(repo_root)
    config = LoomConfig.load_from_repo(repo_root)

    store = TicketStore(loom_dir / "tickets")
    executor = build_executor(
        config.executor,
        autonomous=config.autonomous,
        permissions_path=loom_dir / "permissions.yaml",
        state_dir=loom_dir / "state",
        prompt_patterns_path=loom_dir / "prompt_patterns.yaml",
        log_path=_log_path_for_run(loom_dir, config, log),
    )
    prompt_engine = PromptEngine(standards_path=loom_dir / "standards.md")
    planner = Planner(executor, prompt_engine, store, repo_root=repo_root)

    spec_text = spec_file.read_text(encoding="utf-8")
    tickets = asyncio.run(planner.plan_from_spec(spec_text))

    typer.secho(f"Created {len(tickets)} ticket(s):", fg=typer.colors.GREEN)
    for ticket in tickets:
        deps = f" (depends on {ticket.depends_on})" if ticket.depends_on else ""
        typer.echo(f"  #{ticket.id} {ticket.title}{deps}")


@app.command()
@_handle_errors
def work(
    log: bool | None = typer.Option(
        None, "--log/--no-log", help="Override logging.log_executor_calls for this run."
    ),
) -> None:
    """Run the scheduler: implement and review all currently-ready tickets."""
    repo_root = _repo_root()
    loom_dir = _require_loom_dir(repo_root)
    config = LoomConfig.load_from_repo(repo_root)

    store = TicketStore(loom_dir / "tickets")
    git_workspace = GitWorkspace(repo_root)
    executor = build_executor(
        config.executor,
        autonomous=config.autonomous,
        permissions_path=loom_dir / "permissions.yaml",
        state_dir=loom_dir / "state",
        prompt_patterns_path=loom_dir / "prompt_patterns.yaml",
        log_path=_log_path_for_run(loom_dir, config, log),
    )
    prompt_engine = PromptEngine(standards_path=loom_dir / "standards.md")
    worker = Worker(executor, prompt_engine, git_workspace)
    reviewer = Reviewer(executor, prompt_engine, git_workspace)
    event_bus = EventBus(log_path=loom_dir / "logs" / "events.log")
    scheduler = Scheduler(
        store, worker, reviewer, config, state_dir=loom_dir / "state", event_bus=event_bus
    )

    def _log(event) -> None:
        suffix = f" ticket #{event.ticket_id}" if event.ticket_id is not None else ""
        typer.echo(f"[{event.type}]{suffix}")

    event_bus.subscribe(_log)
    asyncio.run(scheduler.run_once())


@app.command()
@_handle_errors
def status() -> None:
    """Show ticket queue, active worktrees, and recent activity."""
    repo_root = _repo_root()
    _require_loom_dir(repo_root)
    api = DashboardAPI(repo_root)

    grouped = api.tickets_by_status()
    typer.secho("Tickets:", fg=typer.colors.CYAN)
    for s in Status:
        tickets = grouped[s]
        if tickets:
            typer.echo(f"  {s.value}: " + ", ".join(f"#{t.id} {t.title}" for t in tickets))

    awaiting = grouped[Status.AWAITING_INPUT]
    if awaiting:
        typer.secho("\nAwaiting input:", fg=typer.colors.YELLOW, bold=True)
        for ticket in awaiting:
            prompt = api.pending_prompt(ticket.id)
            text = prompt["text"].strip() if prompt else "(no prompt text captured)"
            typer.echo(f"  #{ticket.id} {ticket.title}: {text}")
            typer.echo(f"    -> loom answer {ticket.id} <response>")

    state = api.state_snapshot()
    worktrees = state.get("active_worktrees", {})
    typer.secho(f"\nActive worktrees: {len(worktrees)}", fg=typer.colors.CYAN)
    for ticket_id, info in worktrees.items():
        typer.echo(f"  #{ticket_id} -> {info['branch']} ({info['path']})")

    suggestions = api.pending_suggestions()
    if suggestions:
        typer.secho(f"\nPending suggestions: {len(suggestions)}", fg=typer.colors.YELLOW)
        for path in suggestions:
            typer.echo(f"  {path.name}")


@app.command()
@_handle_errors
def dashboard() -> None:
    """Launch the terminal dashboard."""
    from loom.dashboard.tui import run_dashboard

    repo_root = _repo_root()
    _require_loom_dir(repo_root)
    run_dashboard(repo_root)


@app.command()
@_handle_errors
def answer(ticket_id: int, response: str) -> None:
    """Answer a ticket's pending interactive prompt (see 'loom status').

    For headless use without the dashboard — `loom work` is busy running
    its own async loop in its terminal, so answering has to come from a
    separate invocation."""
    repo_root = _repo_root()
    _require_loom_dir(repo_root)
    api = DashboardAPI(repo_root)

    prompt = api.pending_prompt(ticket_id)
    if prompt is None:
        typer.secho(f"Ticket #{ticket_id} has no pending prompt.", fg=typer.colors.RED)
        raise typer.Exit(code=1)

    api.submit_answer(ticket_id, response)
    typer.secho(f"Sent response to ticket #{ticket_id}.", fg=typer.colors.GREEN)


if __name__ == "__main__":
    app()
