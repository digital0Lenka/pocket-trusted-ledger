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


def test_without_jev_the_guard_is_a_gemini_classifier_call(monkeypatch):
    import sys
    import types

    from app import guard
    from app.config import settings

    monkeypatch.setattr(settings, "jev_base_url", "")
    calls = []

    class FakeLlmError(Exception):
        pass

    def fake_generate_json(*, kind, system, prompt, user_id=None, trace=None):
        calls.append((kind, system, prompt))
        return types.SimpleNamespace(data={"verdict": "spam", "reason": "giveaway link"}, model="gemini-2.5-flash",
                                     tokens_in=120, tokens_out=20, cost_usd=0.00007)

    fake = types.ModuleType("app.llm")
    fake.LlmError, fake.generate_json = FakeLlmError, fake_generate_json
    monkeypatch.setitem(sys.modules, "app.llm", fake)

    assert guard.guard_name() == "gemini"
    g = guard.classify("WIN a free iPhone at spam.example", user_id="U0002")
    assert (g.verdict, g.allowed, g.model) == ("spam", False, "gemini:gemini-2.5-flash")
    assert calls[0][0] == "guard" and calls[0][1] == guard.SYSTEM_PROMPT
    assert (g.tokens_in, g.tokens_out) == (120, 20)
