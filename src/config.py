"""Shared settings for every pipeline step. Loads secrets from the .env file."""

import os

from dotenv import load_dotenv

load_dotenv()


def require(name):
    """Return a required setting, or stop with a clear message when it is not set."""
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value
