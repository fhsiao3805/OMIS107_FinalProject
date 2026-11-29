import json
from datetime import datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from ai_helper import (
    AIRequestError,
    STUDY_GUIDE_MAX_TOKENS,
    ask_ai,
    find_matches,
    generate_study_guide,
    parse_student_request,
    pick_tutor_slot,
)


def test_parse_student_request_returns_valid_details():
    reply = (
        '{"course_hint":"MATH 11","topic":"calculus","days":["Monday"],'
        '"time_of_day":"afternoon","wants":"tutor"}'
    )
    with patch("ai_helper.ask_ai", return_value=reply):
        assert parse_student_request("I need a calculus tutor for MATH 11 Monday afternoon") == {
            "course_hint": "MATH 11",
            "topic": "calculus",
            "days": ["Monday"],
            "time_of_day": "afternoon",
            "wants": "tutor",
        }


def test_parse_student_request_returns_defaults_for_invalid_json():
    with patch("ai_helper.ask_ai", return_value="not valid JSON"):
        assert parse_student_request("I need help") == {
            "course_hint": None,
            "topic": None,
            "days": [],
            "time_of_day": None,
            "wants": "either",
        }


def test_parse_student_request_returns_defaults_for_invalid_fields():
    reply = (
        '{"course_hint":"MATH 11","topic":"calculus","days":["tomorrow"],'
        '"time_of_day":"afternoon","wants":"tutor"}'
    )
    with patch("ai_helper.ask_ai", return_value=reply):
        assert parse_student_request("I need help tomorrow") == {
            "course_hint": None,
            "topic": None,
            "days": [],
            "time_of_day": None,
            "wants": "either",
        }


def test_smart_request_uses_short_ai_timeout_and_token_budget(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("ai_helper.Anthropic") as anthropic_client:
        anthropic_client.return_value.messages.create.return_value.content = []
        assert ask_ai("system", "hello") == ""
        anthropic_client.assert_called_once_with(api_key="test-key", timeout=20)
        anthropic_client.return_value.messages.create.assert_called_once()
        assert anthropic_client.return_value.messages.create.call_args.kwargs["max_tokens"] == 256


def test_parse_student_request_can_report_ai_failure_to_a_route():
    with patch("ai_helper.ask_ai", side_effect=AIRequestError("AI unavailable")):
        with pytest.raises(AIRequestError, match="AI unavailable"):
            parse_student_request("Need help", raise_on_error=True)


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


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, tutor_rows=(), group_rows=()):
        self.tutor_rows = tutor_rows
        self.group_rows = group_rows
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params):
        self.queries.append((query, params))
        rows = self.group_rows if "FROM study_groups" in query else self.tutor_rows
        return FakeResult(rows)


def test_find_matches_returns_matching_open_tutor_slot():
    connection = FakeConnection(
        tutor_rows=[
            {
                "starts_at": "2099-01-02T02:00:00Z",
                "ends_at": "2099-01-02T03:00:00Z",
                "match_name": "Avery Tutor",
                "subject": "CSCI",
                "number": "10",
                "title": "Introduction to Computer Science",
            }
        ]
    )
    with (
        patch("ai_helper.database.database_url", return_value="database-url"),
        patch("ai_helper.database.connect", return_value=connection),
    ):
        matches = find_matches(
            {
                "course_hint": "csci 10",
                "days": ["Thursday"],
                "time_of_day": "evening",
                "wants": "tutor",
            }
        )

    assert matches == [
        {
            "type": "tutor",
            "name": "Avery Tutor",
            "course": "CSCI 10: Introduction to Computer Science",
            "day": "Thursday",
            "time": "6:00 PM–7:00 PM",
        }
    ]
    query, params = connection.queries[0]
    assert "s.cancelled_at IS NULL" in query
    assert "NOT EXISTS (SELECT 1 FROM bookings" in query
    assert params[1:] == ("%csci 10%",) * 4


def test_find_matches_uses_study_group_topic_and_skips_other_days():
    connection = FakeConnection(
        group_rows=[
            {
                "starts_at": "2099-01-02T02:00:00Z",
                "ends_at": "2099-01-02T03:00:00Z",
                "match_name": "Midterm review",
                "creator_name": "Jordan Student",
                "subject": "FNCE",
                "number": "121",
                "title": "Corporate Finance",
            },
            {
                "starts_at": "2099-01-03T02:00:00Z",
                "ends_at": "2099-01-03T03:00:00Z",
                "match_name": "Friday review",
                "creator_name": "Casey Student",
                "subject": "FNCE",
                "number": "121",
                "title": "Corporate Finance",
            },
        ]
    )
    with (
        patch("ai_helper.database.database_url", return_value="database-url"),
        patch("ai_helper.database.connect", return_value=connection),
    ):
        matches = find_matches(
            {
                "course_hint": None,
                "days": ["Thursday"],
                "time_of_day": "evening",
                "wants": "study_group",
            }
        )

    assert matches == [
        {
            "type": "study_group",
            "name": "Midterm review",
            "course": "FNCE 121: Corporate Finance",
            "day": "Thursday",
            "time": "6:00 PM–7:00 PM",
            "created_by": "Jordan Student",
        }
    ]
    assert len(connection.queries) == 1
    assert "FROM study_groups" in connection.queries[0][0]
    assert "m.group_id = g.id) < g.capacity" in connection.queries[0][0]


SLOTS = [
    {"id": 7, "tutor": "Pat Doe", "courses": ["OMIS 30 Database Systems"], "day": "Thursday", "date": "Dec 3",
     "time": "6:00 PM–7:00 PM", "location": "Library", "tutor_note": "SQL joins and normalization"},
    {"id": 9, "tutor": "Sam Lee", "courses": ["MATH 11 Calculus"], "day": "Monday", "date": "Nov 30",
     "time": "10:00 AM–11:00 AM", "location": "Zoom", "tutor_note": ""},
]
TODAY = datetime(2026, 11, 28, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles"))


def claude_reply(text, stop_reason="end_turn"):
    response = MagicMock(id="msg_1", model="claude-haiku-5-5", stop_reason=stop_reason, content=[MagicMock(type="text", text=text)])
    response.usage.input_tokens = 300
    response.usage.output_tokens = 40
    return response


def test_pick_tutor_slot_sends_slots_and_returns_valid_pick(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("ai_helper.Anthropic") as anthropic_client:
        create = anthropic_client.return_value.messages.create
        create.return_value = claude_reply('{"slot_id": 7, "reason": "Pat teaches OMIS 30 on Thursday evening."}')
        result = pick_tutor_slot("SQL joins, Thursday evenings", SLOTS, TODAY)

    request = create.call_args.kwargs
    assert request["output_config"]["format"]["schema"]["required"] == ["slot_id", "reason"]
    message = request["messages"][0]["content"]
    assert "Today is Saturday, November 28, 2026." in message
    assert "<student_request>\nSQL joins, Thursday evenings\n</student_request>" in message
    assert '- id 7: Pat Doe, teaches OMIS 30 Database Systems. Thursday Dec 3, 6:00 PM–7:00 PM.' in message
    assert 'Tutor\'s message: "SQL joins and normalization"' in message
    assert result["slot_id"] == 7
    assert result["reason"] == "Pat teaches OMIS 30 on Thursday evening."
    assert result["exchange"]["request"]["system"] == request["system"]
    assert result["exchange"]["response"]["text"] == '{"slot_id": 7, "reason": "Pat teaches OMIS 30 on Thursday evening."}'


def test_pick_tutor_slot_accepts_no_match_and_rejects_made_up_ids(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("ai_helper.Anthropic") as anthropic_client:
        create = anthropic_client.return_value.messages.create
        create.return_value = claude_reply('{"slot_id": null, "reason": "No tutor teaches databases on Thursday."}')
        assert pick_tutor_slot("SQL", SLOTS, TODAY)["slot_id"] is None

        create.return_value = claude_reply('{"slot_id": 42, "reason": "Slot 42 is perfect."}')
        made_up = pick_tutor_slot("SQL", SLOTS, TODAY)
        assert made_up["slot_id"] is None
        assert "isn't on the open list" in made_up["reason"]


def test_pick_tutor_slot_reports_unusable_replies_with_the_exchange(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("ai_helper.Anthropic") as anthropic_client:
        create = anthropic_client.return_value.messages.create
        for reply, stop_reason, message in [
            ("", "refusal", "declined"),
            ('{"slot_id": 7', "max_tokens", "cut off"),
            ("not json", "end_turn", "couldn't be read"),
            ('{"slot_id": 7, "reason": " "}', "end_turn", "couldn't be read"),
        ]:
            create.return_value = claude_reply(reply, stop_reason)
            with pytest.raises(AIRequestError, match=message) as err:
                pick_tutor_slot("SQL", SLOTS, TODAY)
            assert err.value.exchange["response"]["stop_reason"] == stop_reason


def test_pick_tutor_slot_needs_an_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(AIRequestError, match="not configured"):
        pick_tutor_slot("SQL", SLOTS, TODAY)
