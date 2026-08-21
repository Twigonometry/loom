from pathlib import Path

import pytest

from loom.executors.file_edit import EditApplyError, apply_edit_blocks


def test_apply_search_replace_block_updates_existing_file(tmp_path: Path):
    (tmp_path / "a.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    text = (
        "<<<<<<< SEARCH a.py\n"
        "x = 1\n"
        "=======\n"
        "x = 100\n"
        ">>>>>>> REPLACE"
    )

    changed = apply_edit_blocks(tmp_path, text)

    assert changed == [tmp_path / "a.py"]
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 100\ny = 2\n"


def test_apply_create_block_writes_new_file(tmp_path: Path):
    text = "<<<<<<< CREATE sub/new.py\nprint('hi')\n>>>>>>> REPLACE"

    changed = apply_edit_blocks(tmp_path, text)

    assert changed == [tmp_path / "sub" / "new.py"]
    assert (tmp_path / "sub" / "new.py").read_text(encoding="utf-8") == "print('hi')\n"


def test_apply_multiple_blocks_in_one_response(tmp_path: Path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    text = (
        "<<<<<<< CREATE b.py\n"
        "y = 2\n"
        ">>>>>>> REPLACE\n\n"
        "<<<<<<< SEARCH a.py\n"
        "x = 1\n"
        "=======\n"
        "x = 2\n"
        ">>>>>>> REPLACE"
    )

    changed = apply_edit_blocks(tmp_path, text)

    assert set(changed) == {tmp_path / "b.py", tmp_path / "a.py"}
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert (tmp_path / "b.py").read_text(encoding="utf-8") == "y = 2\n"


def test_search_block_targeting_missing_file_raises(tmp_path: Path):
    text = "<<<<<<< SEARCH missing.py\nx = 1\n=======\nx = 2\n>>>>>>> REPLACE"

    with pytest.raises(EditApplyError, match="missing file"):
        apply_edit_blocks(tmp_path, text)


def test_search_block_matching_zero_times_raises(tmp_path: Path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    text = "<<<<<<< SEARCH a.py\nx = 999\n=======\nx = 2\n>>>>>>> REPLACE"

    with pytest.raises(EditApplyError, match="matched 0 times"):
        apply_edit_blocks(tmp_path, text)


def test_search_block_matching_multiple_times_raises(tmp_path: Path):
    (tmp_path / "a.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
    text = "<<<<<<< SEARCH a.py\nx = 1\n=======\nx = 2\n>>>>>>> REPLACE"

    with pytest.raises(EditApplyError, match="matched 2 times"):
        apply_edit_blocks(tmp_path, text)


def test_no_blocks_found_raises(tmp_path: Path):
    with pytest.raises(EditApplyError, match="No SEARCH/REPLACE or CREATE blocks"):
        apply_edit_blocks(tmp_path, "just some prose, no edit blocks")


def test_no_blocks_found_error_includes_raw_output(tmp_path: Path):
    with pytest.raises(EditApplyError, match="the model actually said this"):
        apply_edit_blocks(tmp_path, "the model actually said this instead of an edit block")
