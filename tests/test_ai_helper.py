from unittest.mock import patch

from ai_helper import parse_student_request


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
