import pytest

from app.guard import GuardError, parse_guard_output


def test_parses_plain_json_verdict():
    assert parse_guard_output('{"verdict": "spam", "reason": "advertising"}') == ("spam", "advertising")


def test_parses_json_wrapped_in_code_fences():
    assert parse_guard_output('```json\n{"verdict": "allowed", "reason": "ok"}\n```')[0] == "allowed"


def test_accepts_label_key_and_aliases():
    assert parse_guard_output('{"label": "injection"}')[0] == "prompt_injection"
    assert parse_guard_output('{"classification": "off-topic"}')[0] == "off_topic"
    assert parse_guard_output('{"verdict": "safe"}')[0] == "allowed"


def test_falls_back_to_bare_label_in_free_text():
    assert parse_guard_output("Verdict: inappropriate.")[0] == "inappropriate"


def test_prompt_injection_wins_over_shorter_words():
    assert parse_guard_output("this is prompt_injection, not allowed")[0] == "prompt_injection"


@pytest.mark.parametrize("bad", ["", "   ", "banana", '{"foo": "bar"}'])
def test_unusable_output_raises(bad):
    with pytest.raises(GuardError):
        parse_guard_output(bad)
