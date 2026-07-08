from pathlib import Path

from loom.prompts.engine import NO_STANDARDS_TEXT, PromptEngine
from loom.tickets.model import Ticket


def make_ticket() -> Ticket:
    return Ticket(
        id=7,
        title="Add OAuth refresh endpoint",
        sections={
            "Description": "Add a refresh endpoint with a { curly brace } in it.",
            "Acceptance Criteria": "Returns a new token.",
            "Constraints": "Must not break existing sessions.",
        },
    )


def test_plan_prompt_includes_spec_and_defaults_standards():
    engine = PromptEngine(standards_path=None)
    prompt = engine.build_plan_prompt("Build a widget.")
    assert "Build a widget." in prompt
    assert NO_STANDARDS_TEXT in prompt


def test_implement_prompt_handles_curly_braces_safely():
    engine = PromptEngine(standards_path=None)
    prompt = engine.build_implement_prompt(make_ticket())
    assert "Add OAuth refresh endpoint" in prompt
    assert "{ curly brace }" in prompt


def test_standards_file_is_included_when_present(tmp_path: Path):
    standards_path = tmp_path / "standards.md"
    standards_path.write_text("Use type hints everywhere.", encoding="utf-8")
    engine = PromptEngine(standards_path=standards_path)
    prompt = engine.build_review_prompt(make_ticket(), diff="+ some diff")
    assert "Use type hints everywhere." in prompt
    assert "+ some diff" in prompt


def test_fix_prompt_includes_review_comments():
    engine = PromptEngine(standards_path=None)
    prompt = engine.build_fix_prompt(make_ticket(), review_comments="Fix the bug.", diff="- old\n+ new")
    assert "Fix the bug." in prompt
    assert "- old\n+ new" in prompt
