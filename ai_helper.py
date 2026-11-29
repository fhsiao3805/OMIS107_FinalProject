"""A small helper for sending messages to Anthropic's AI service."""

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
