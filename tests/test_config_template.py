from loom.config_template import get_nested, load_descriptors, set_nested


def test_load_descriptors_covers_expected_fields():
    descriptors = load_descriptors()
    paths = {d["path"] for d in descriptors}

    assert "executor.provider" in paths
    assert "autonomous.enabled" in paths
    assert "autonomous.max_review_iterations" in paths
    for d in descriptors:
        assert "path" in d
        assert "prompt" in d
        assert "default" in d


def test_load_descriptors_provider_choices_match_implemented_executors():
    descriptors = load_descriptors()
    provider = next(d for d in descriptors if d["path"] == "executor.provider")
    assert set(provider["choices"]) == {"mock", "claude-code", "openai", "ollama", "vllm"}


def test_get_nested_reads_dotted_path():
    data = {"executor": {"provider": "mock"}, "autonomous": {"enabled": True}}
    assert get_nested(data, "executor.provider") == "mock"
    assert get_nested(data, "autonomous.enabled") is True


def test_get_nested_missing_path_returns_none():
    assert get_nested({}, "executor.provider") is None
    assert get_nested({"executor": {}}, "executor.provider") is None


def test_set_nested_creates_intermediate_dicts():
    data: dict = {}
    set_nested(data, "executor.provider", "claude-code")
    set_nested(data, "autonomous.max_parallel_agents", 8)

    assert data == {
        "executor": {"provider": "claude-code"},
        "autonomous": {"max_parallel_agents": 8},
    }


def test_set_then_get_round_trips_every_descriptor_path():
    data: dict = {}
    for descriptor in load_descriptors():
        set_nested(data, descriptor["path"], "placeholder")
    for descriptor in load_descriptors():
        assert get_nested(data, descriptor["path"]) == "placeholder"
