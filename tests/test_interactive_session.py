from pathlib import Path

import pytest

from loom.executors.interactive_session import (
    InteractiveSession,
    PromptDetector,
    load_prompt_patterns,
    match_allow_list,
)
from loom.scheduler import mailbox


class FakePty:
    """Feeds canned output chunks in order; becomes not-alive once exhausted."""

    def __init__(self, chunks: list[str], exit_code: int = 0):
        self._chunks = list(chunks)
        self._final_exit_code = exit_code
        self.exit_code = None
        self.written: list[str] = []
        self._alive = True

    def read(self, size: int = 4096) -> str:
        if self._chunks:
            return self._chunks.pop(0)
        return ""

    def write(self, data: str) -> None:
        self.written.append(data)

    def is_alive(self) -> bool:
        if self._chunks:
            return True
        self._alive = False
        self.exit_code = self._final_exit_code
        return False


IMMEDIATE_DETECTOR = PromptDetector(idle_seconds=0)


def test_prompt_detector_matches_numbered_menu():
    assert IMMEDIATE_DETECTOR.looks_like_prompt("Do this?\n1. Yes\n2. No\n", 0, 1) is True


def test_prompt_detector_requires_idle_time():
    detector = PromptDetector(idle_seconds=5)
    assert detector.looks_like_prompt("1. Yes\n2. No\n", last_output_at=10, now=10.1) is False


def test_prompt_detector_no_match_on_plain_output():
    assert IMMEDIATE_DETECTOR.looks_like_prompt("implementing feature...\n", 0, 1) is False


def test_load_prompt_patterns_falls_back_to_default_when_missing(tmp_path: Path):
    patterns = load_prompt_patterns(tmp_path / "missing.yaml")
    assert any("y/n" in p for p in patterns)


def test_load_prompt_patterns_reads_custom_file(tmp_path: Path):
    path = tmp_path / "prompt_patterns.yaml"
    path.write_text("patterns:\n  - 'CUSTOM_MARKER'\n", encoding="utf-8")
    assert load_prompt_patterns(path) == ["CUSTOM_MARKER"]


def test_match_allow_list_matches_edit_glob_with_directory():
    permissions = {"allow": {"edit": ["**/*.py"], "bash": []}}
    assert match_allow_list("Allow edit to src/greet.py?", permissions) is True


def test_match_allow_list_matches_bare_filename():
    permissions = {"allow": {"edit": ["**/*.py"], "bash": []}}
    assert match_allow_list("Allow edit to greet.py?", permissions) is True


def test_match_allow_list_matches_bash_prefix():
    permissions = {"allow": {"edit": [], "bash": ["git commit *"]}}
    assert match_allow_list("Run `git commit -m fix`?", permissions) is True


def test_match_allow_list_no_match_returns_false():
    permissions = {"allow": {"edit": ["**/*.py"], "bash": ["git status"]}}
    assert match_allow_list("Allow running rm -rf /?", permissions) is False


@pytest.mark.asyncio
async def test_session_resolves_prompt_via_human_mailbox_answer(tmp_path: Path):
    mailbox.write_answer(tmp_path, ticket_id=1, response="1")  # pre-seeded so no real waiting
    fake = FakePty(chunks=["implementing...\n", "Allow this edit?\n1. Yes\n2. No\n"], exit_code=0)
    session = InteractiveSession(fake, ticket_id=1, state_dir=tmp_path, detector=IMMEDIATE_DETECTOR)

    output, exit_code = await session.run()

    assert "Allow this edit?" in output
    assert exit_code == 0
    assert fake.written == ["1\r"]
    assert mailbox.read_prompt(tmp_path, 1) is None
    assert mailbox.read_answer(tmp_path, 1) is None


@pytest.mark.asyncio
async def test_session_auto_resolves_via_autonomous_allow_list_without_mailbox(tmp_path: Path):
    fake = FakePty(chunks=["Allow edit to src/greet.py?\n1. Yes\n2. No\n"], exit_code=0)
    permissions = {"allow": {"edit": ["**/*.py"], "bash": []}}
    session = InteractiveSession(
        fake, ticket_id=2, state_dir=tmp_path, detector=IMMEDIATE_DETECTOR, permissions=permissions
    )

    output, exit_code = await session.run()

    assert fake.written == ["1\r"]
    assert mailbox.read_prompt(tmp_path, 2) is None  # never wrote a mailbox prompt


@pytest.mark.asyncio
async def test_session_escalates_to_human_when_prompt_not_on_allow_list(tmp_path: Path):
    mailbox.write_answer(tmp_path, ticket_id=3, response="2")
    fake = FakePty(chunks=["Allow running rm -rf /?\n1. Yes\n2. No\n"], exit_code=0)
    permissions = {"allow": {"edit": ["**/*.py"], "bash": ["git status"]}}
    session = InteractiveSession(
        fake, ticket_id=3, state_dir=tmp_path, detector=IMMEDIATE_DETECTOR, permissions=permissions
    )

    await session.run()

    assert fake.written == ["2\r"]


@pytest.mark.asyncio
async def test_session_returns_full_output_and_nonzero_exit_code(tmp_path: Path):
    fake = FakePty(chunks=["plain output, no prompts\n"], exit_code=1)
    session = InteractiveSession(fake, ticket_id=4, state_dir=tmp_path, detector=IMMEDIATE_DETECTOR)

    output, exit_code = await session.run()

    assert output == "plain output, no prompts\n"
    assert exit_code == 1
    assert fake.written == []
