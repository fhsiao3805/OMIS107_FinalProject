"""A small helper for sending messages to Anthropic's AI service."""

import json
import os

from anthropic import (
    APIConnectionError,
    APITimeoutError,
    Anthropic,
    AnthropicError,
    AuthenticationError,
)
from dotenv import load_dotenv

load_dotenv()

# Change this value to use a different Anthropic model.
MODEL_NAME = "claude-haiku-5-5"
REQUEST_TIMEOUT_SECONDS = 30


def ask_ai(system_prompt, user_message):
    """Send a prompt and message to the AI, returning its reply or a friendly error."""
    # Keep the secret key in the environment rather than in the source code.
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return "The AI service is not configured. Please set the ANTHROPIC_API_KEY environment variable."

    try:
        # The timeout prevents a slow network request from holding up the site indefinitely.
        client = Anthropic(api_key=api_key, timeout=REQUEST_TIMEOUT_SECONDS)
        response = client.messages.create(
            model=MODEL_NAME,
            max_tokens=1024,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )

        # The reply can contain different kinds of content blocks; return the text parts.
        return "\n".join(
            block.text for block in response.content if block.type == "text"
        ).strip()
    except AuthenticationError:
        return "The AI service rejected the API key. Please check ANTHROPIC_API_KEY."
    except APITimeoutError:
        return "The AI service took too long to respond. Please try again."
    except APIConnectionError:
        return "Could not connect to the AI service. Please check your internet connection and try again."
    except AnthropicError:
        return "The AI service could not complete your request. Please try again later."


def parse_student_request(text):
    """Turn a student's message into the expected request details, or safe defaults."""
    # These defaults are returned if the AI reply cannot be parsed or checked.
    empty_request = {
        "course_hint": None,
        "topic": None,
        "days": [],
        "time_of_day": None,
        "wants": "either",
    }
    weekdays = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}
    system_prompt = """Read the student's message and extract only details the student actually said.
Never invent or guess details. If course_hint, topic, or time_of_day is unclear, use null.
Use full weekday names in days, or [] if no days were mentioned. For wants, use "tutor"
or "study_group" only when the student clearly asks for one; otherwise use "either".
Reply ONLY with one valid JSON object with exactly these keys and values:
{
  "course_hint": string or null,
  "topic": string or null,
  "days": list of weekday names or [],
  "time_of_day": "morning" | "afternoon" | "evening" | null,
  "wants": "tutor" | "study_group" | "either"
}
Do not include markdown or any text outside the JSON object."""

    # Ask the existing helper to get a structured reply from the AI.
    reply = ask_ai(system_prompt, text)
    if not isinstance(reply, str):
        return empty_request

    # Convert the JSON text into Python values; malformed replies use the defaults.
    try:
        result = json.loads(reply)
    except (json.JSONDecodeError, RecursionError):
        return empty_request

    # Check every field so unexpected AI output never reaches the rest of the app.
    if not isinstance(result, dict) or set(result) != set(empty_request):
        return empty_request
    if not all(
        result[field] is None or isinstance(result[field], str)
        for field in ("course_hint", "topic")
    ):
        return empty_request
    if result["time_of_day"] not in (None, "morning", "afternoon", "evening"):
        return empty_request
    if not isinstance(result["days"], list) or not all(
        isinstance(day, str) and day in weekdays for day in result["days"]
    ):
        return empty_request
    if result["wants"] not in ("tutor", "study_group", "either"):
        return empty_request

    return result
