import json
from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from ai_helper import (
    AIRequestError,
    STUDY_GUIDE_MAX_TOKENS,
    ask_ai,
    generate_study_guide,
    interpret_help_request,
)


def test_ask_ai_uses_short_timeout_and_default_token_budget(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("ai_helper.Anthropic") as anthropic_client:
        anthropic_client.return_value.messages.create.return_value.content = []
        assert ask_ai("system", "hello") == ""
        anthropic_client.assert_called_once_with(api_key="test-key", timeout=20)
        anthropic_client.return_value.messages.create.assert_called_once()
        assert anthropic_client.return_value.messages.create.call_args.kwargs["max_tokens"] == 256


def test_generate_study_guide_validates_json_and_uses_larger_token_budget():
    guide = {
        "summary": "Review derivatives and their applications. Practice interpreting rates of change.",
        "key_concepts": ["Derivative", "Chain rule", "Rate of change"],
        "agenda": [
            {"minutes": 10, "activity": "Review derivative rules"},
            {"minutes": 20, "activity": "Work through practice problems"},
        ],
        "practice_questions": ["Question one?", "Question two?", "Question three?"],
    }
    with patch("ai_helper.ask_ai", return_value=json.dumps(guide)) as ask:
        assert generate_study_guide("Derivatives and the chain rule", 30) == guide

    assert ask.call_args.kwargs["max_tokens"] == STUDY_GUIDE_MAX_TOKENS
    assert ask.call_args.kwargs["raise_on_error"] is True
    assert "30 minutes" in ask.call_args.args[1]


def test_generate_study_guide_returns_friendly_error_for_non_course_text():
    with patch("ai_helper.ask_ai", return_value='{"error":"Not a course topic"}'):
        assert generate_study_guide("What is the weather?", 30) == {
            "error": "Please provide course topics for a study guide."
        }


def test_generate_study_guide_rejects_bad_json_and_wrong_agenda_total():
    with patch("ai_helper.ask_ai", return_value="not JSON"):
        assert "error" in generate_study_guide("Derivatives", 30)

    guide = {
        "summary": "Review derivatives and practice using their rules.",
        "key_concepts": ["Derivative", "Chain rule", "Rate of change"],
        "agenda": [{"minutes": 29, "activity": "Review derivatives"}],
        "practice_questions": ["Question one?", "Question two?", "Question three?"],
    }
    with patch("ai_helper.ask_ai", return_value=json.dumps(guide)):
        assert "error" in generate_study_guide("Derivatives", 30)


def test_generate_study_guide_returns_friendly_ai_failure():
    with patch("ai_helper.ask_ai", side_effect=AIRequestError("AI timed out")):
        assert generate_study_guide("Derivatives", 30) == {"error": "AI timed out"}


TODAY = datetime(2026, 11, 28, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles"))


def claude_reply(text, stop_reason="end_turn"):
    response = MagicMock(id="msg_1", model="claude-haiku-5-5", stop_reason=stop_reason, content=[MagicMock(type="text", text=text)])
    response.usage.input_tokens = 300
    response.usage.output_tokens = 40
    return response


GOOD_REPLY = json.dumps({
    "summary": "You need help with SQL joins on Thursday evenings.",
    "course_codes": ["omis105", "OMIS 30", "not a code"],
    "search_terms": ["SQL", " database ", ""],
    "times": [
        {"day": "Thursday", "start": "17:00", "end": "22:00"},
        {"day": "any", "start": "9:30", "end": "11:00"},
        {"day": "Friday", "start": "25:00", "end": "26:00"},  # unreadable: dropped
        {"day": "Friday", "start": "12:00", "end": "11:00"},  # ends before it starts: dropped
    ],
})


def test_interpret_help_request_sends_the_request_and_cleans_the_reply(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("ai_helper.Anthropic") as anthropic_client:
        create = anthropic_client.return_value.messages.create
        create.return_value = claude_reply(GOOD_REPLY)
        result = interpret_help_request("SQL joins, Thursday evenings", TODAY)

    request = create.call_args.kwargs
    assert request["output_config"]["format"]["schema"]["required"] == ["summary", "course_codes", "search_terms", "times"]
    message = request["messages"][0]["content"]
    assert "Today is Saturday, November 28, 2026." in message
    assert "<student_request>\nSQL joins, Thursday evenings\n</student_request>" in message
    assert result["summary"] == "You need help with SQL joins on Thursday evenings."
    assert result["course_codes"] == [("OMIS", "105"), ("OMIS", "30")]
    assert result["search_terms"] == ["SQL", "database"]
    assert result["times"] == [{"day": "Thursday", "start": 17 * 60, "end": 22 * 60}, {"day": None, "start": 9 * 60 + 30, "end": 11 * 60}]
    assert result["exchange"]["request"]["system"] == request["system"]
    assert result["exchange"]["response"]["text"] == GOOD_REPLY


def test_interpret_help_request_reports_unusable_replies_with_the_exchange(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("ai_helper.Anthropic") as anthropic_client:
        create = anthropic_client.return_value.messages.create
        for reply, stop_reason, message in [
            ("", "refusal", "declined"),
            ('{"summary": "x"', "max_tokens", "cut off"),
            ("not json", "end_turn", "couldn't be read"),
            ('{"summary": " ", "course_codes": [], "search_terms": [], "times": []}', "end_turn", "couldn't be read"),
            ('{"summary": "x", "course_codes": "OMIS 105", "search_terms": [], "times": []}', "end_turn", "couldn't be read"),
        ]:
            create.return_value = claude_reply(reply, stop_reason)
            with pytest.raises(AIRequestError, match=message) as err:
                interpret_help_request("SQL", TODAY)
            assert err.value.exchange["response"]["stop_reason"] == stop_reason


def test_interpret_help_request_needs_an_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(AIRequestError, match="not configured"):
        interpret_help_request("SQL", TODAY)
