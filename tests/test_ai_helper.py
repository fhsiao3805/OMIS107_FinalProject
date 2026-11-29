import json
from unittest.mock import patch

import pytest

from ai_helper import (
    AIRequestError,
    STUDY_GUIDE_MAX_TOKENS,
    ask_ai,
    find_matches,
    generate_study_guide,
    parse_student_request,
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
