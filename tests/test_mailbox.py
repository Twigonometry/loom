from pathlib import Path

from loom.scheduler import mailbox


def test_prompt_round_trip(tmp_path: Path):
    assert mailbox.read_prompt(tmp_path, 1) is None

    mailbox.write_prompt(tmp_path, 1, "Allow edit?")
    prompt = mailbox.read_prompt(tmp_path, 1)
    assert prompt["text"] == "Allow edit?"
    assert "detected_at" in prompt

    mailbox.clear_prompt(tmp_path, 1)
    assert mailbox.read_prompt(tmp_path, 1) is None


def test_answer_round_trip(tmp_path: Path):
    assert mailbox.read_answer(tmp_path, 1) is None

    mailbox.write_answer(tmp_path, 1, "yes")
    assert mailbox.read_answer(tmp_path, 1) == "yes"

    mailbox.clear_answer(tmp_path, 1)
    assert mailbox.read_answer(tmp_path, 1) is None


def test_sessions_for_different_tickets_are_isolated(tmp_path: Path):
    mailbox.write_prompt(tmp_path, 1, "prompt for 1")
    mailbox.write_prompt(tmp_path, 2, "prompt for 2")

    assert mailbox.read_prompt(tmp_path, 1)["text"] == "prompt for 1"
    assert mailbox.read_prompt(tmp_path, 2)["text"] == "prompt for 2"

    mailbox.clear_prompt(tmp_path, 1)
    assert mailbox.read_prompt(tmp_path, 1) is None
    assert mailbox.read_prompt(tmp_path, 2) is not None
