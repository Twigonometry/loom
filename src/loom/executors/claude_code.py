"""Executor backed by the `claude` CLI, run non-interactively (print mode)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

from loom.executors.base import (
    ExecutorContext,
    ExecutorProcessError,
    ImplementResult,
    PlanResult,
    ReviewResult,
)
from loom.executors.interactive_session import InteractiveSession, PromptDetector, load_prompt_patterns
from loom.executors.parsing import extract_tickets_list, extract_yaml_block
from loom.permissions import DEFAULT_PERMISSIONS, to_claude_settings

_PREVIEW_LIMIT = 2000


def _preview(text: str) -> str:
    text = text.strip()
    if len(text) <= _PREVIEW_LIMIT:
        return text
    return text[:_PREVIEW_LIMIT] + f"\n... ({len(text) - _PREVIEW_LIMIT} more characters truncated)"


class ClaudeCodeExecutor:
    def __init__(
        self,
        model: str | None = None,
        binary: str = "claude",
        anthropic_base_url: str | None = None,
        anthropic_auth_token: str | None = None,
        anthropic_api_key: str | None = None,
        autonomous: bool = False,
        permissions: dict | None = None,
        interactive: bool = False,
        state_dir: Path | None = None,
        prompt_patterns_path: Path | None = None,
    ):
        self.model = model
        self.binary = binary
        # For routing through a local model server (e.g. Ollama's Claude Code
        # integration) instead of the real Anthropic API.
        self.anthropic_base_url = anthropic_base_url
        self.anthropic_auth_token = anthropic_auth_token
        self.anthropic_api_key = anthropic_api_key
        # Autonomous mode: scoped auto-accept via a translated
        # .claude/settings.json, not a blanket permission bypass. Only
        # applies to implement/fix — the verbs that actually edit files or
        # run bash — not plan/review.
        self.autonomous = autonomous
        self.permissions = permissions or DEFAULT_PERMISSIONS
        # Interactive mode: run implement/fix through a real PTY so a
        # permission prompt `-p` mode would otherwise block forever on (no
        # TTY to answer) can be detected and answered — see
        # interactive_session.py. Requires state_dir (the mailbox location)
        # to actually take effect.
        self.interactive = interactive
        self.state_dir = state_dir
        self.prompt_patterns_path = prompt_patterns_path

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        if self.anthropic_base_url:
            env["ANTHROPIC_BASE_URL"] = self.anthropic_base_url
        if self.anthropic_auth_token:
            env["ANTHROPIC_AUTH_TOKEN"] = self.anthropic_auth_token
        if self.anthropic_api_key:
            env["ANTHROPIC_API_KEY"] = self.anthropic_api_key
        if self.model:
            # `--model` alone isn't enough against a custom ANTHROPIC_BASE_URL:
            # Claude Code validates it against Anthropic's own known model
            # catalog and silently falls back to its internal default
            # (e.g. claude-opus-4-...) for a name it doesn't recognize —
            # which is exactly what a local/third-party model name is.
            # ANTHROPIC_MODEL is the same env-var passthrough mechanism as
            # the three above and is what actually reaches a custom endpoint.
            env["ANTHROPIC_MODEL"] = self.model
        return env

    def _write_permission_settings(self, cwd: Path) -> None:
        settings_dir = cwd / ".claude"
        settings_dir.mkdir(parents=True, exist_ok=True)
        settings = to_claude_settings(self.permissions)
        (settings_dir / "settings.json").write_text(
            json.dumps(settings, indent=2), encoding="utf-8"
        )

    def _resolve_binary(self) -> str:
        # asyncio.create_subprocess_exec and the PTY libraries call CreateProcess
        # directly on Windows, which does NOT do the shell's PATHEXT-based
        # extension search — a bare "claude" fails with WinError 2 even though
        # it works fine typed into a terminal, because npm installs it as
        # claude.cmd. shutil.which() does the same PATHEXT resolution a shell
        # would, so resolve to a real path up front instead of guessing.
        resolved = shutil.which(self.binary)
        if resolved is None:
            raise FileNotFoundError(
                f"'{self.binary}' not found on PATH. Is Claude Code installed "
                "and available in this shell?"
            )
        return resolved

    def _argv(self, prompt: str, extra_args: list[str] | None) -> list[str]:
        args = [self._resolve_binary(), "-p", prompt]
        if self.model:
            args += ["--model", self.model]
        if extra_args:
            args += extra_args
        return args

    async def _run(self, prompt: str, cwd, extra_args: list[str] | None = None) -> tuple[str, str, int]:
        proc = await asyncio.create_subprocess_exec(
            *self._argv(prompt, extra_args),
            cwd=cwd,
            env=self._env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        return (
            stdout.decode("utf-8", errors="replace"),
            stderr.decode("utf-8", errors="replace"),
            proc.returncode,
        )

    async def _run_interactive(
        self, ctx: ExecutorContext, extra_args: list[str] | None
    ) -> tuple[str, int]:
        # Lazy import: constructing a real PtySession requires pywinpty/
        # ptyprocess, which non-interactive usage (the default) shouldn't
        # need installed/working to simply import this module.
        from loom.executors.pty_session import PtySession

        pty = PtySession(self._argv(ctx.prompt, extra_args), cwd=ctx.worktree, env=self._env())
        detector = PromptDetector(patterns=load_prompt_patterns(self.prompt_patterns_path))
        session = InteractiveSession(
            pty,
            ticket_id=ctx.ticket_id,
            state_dir=self.state_dir,
            detector=detector,
            permissions=self.permissions if self.autonomous else None,
        )
        return await session.run()

    async def _run_checked(self, prompt: str, cwd, extra_args: list[str] | None = None) -> str:
        """Runs `claude` non-interactively and returns stdout — raises
        ExecutorProcessError immediately on a non-zero exit code, before
        the caller ever attempts to parse the output as YAML/edit blocks.
        A failed process (bad auth, unknown model, network error...)
        otherwise looks just like malformed output and produces a
        confusing MissingStructuredOutput instead of the real problem."""
        stdout, stderr, returncode = await self._run(prompt, cwd, extra_args=extra_args)
        if returncode != 0:
            detail = _preview(stderr) or _preview(stdout) or "(no output)"
            raise ExecutorProcessError(
                f"'claude' exited with code {returncode}: {detail}",
                returncode=returncode,
                stderr=stderr,
            )
        return stdout

    async def _run_editing_checked(self, ctx: ExecutorContext) -> str:
        extra_args = None
        if self.autonomous:
            self._write_permission_settings(ctx.worktree)
            extra_args = ["--permission-mode", "acceptEdits"]

        if self.interactive and self.state_dir is not None:
            output, exit_code = await self._run_interactive(ctx, extra_args)
            if exit_code != 0:
                raise ExecutorProcessError(
                    f"'claude' exited with code {exit_code}: {_preview(output) or '(no output)'}",
                    returncode=exit_code,
                    stderr=output,
                )
            return output
        return await self._run_checked(ctx.prompt, ctx.worktree, extra_args=extra_args)

    async def plan(self, ctx: ExecutorContext) -> PlanResult:
        output = await self._run_checked(ctx.prompt, ctx.worktree)
        parsed = extract_yaml_block(output)
        tickets = extract_tickets_list(parsed)
        return PlanResult(tickets=tickets, raw_output=output)

    async def implement(self, ctx: ExecutorContext) -> ImplementResult:
        output = await self._run_editing_checked(ctx)
        return ImplementResult(raw_output=output, success=True)

    async def review(self, ctx: ExecutorContext) -> ReviewResult:
        output = await self._run_checked(ctx.prompt, ctx.worktree)
        parsed = extract_yaml_block(output)
        return ReviewResult(
            passed=bool(parsed.get("passed", False)),
            comments=str(parsed.get("comments", "")),
            raw_output=output,
        )

    async def fix(self, ctx: ExecutorContext) -> ImplementResult:
        return await self.implement(ctx)
