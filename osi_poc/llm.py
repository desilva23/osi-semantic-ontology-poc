"""Groq client setup. Reads GROQ_API_KEY and GROQ_MODEL from the environment or .env."""

from __future__ import annotations

import os

from dotenv import load_dotenv

from . import ROOT

load_dotenv(ROOT / ".env")

DEFAULT_MODEL = "openai/gpt-oss-120b"


class LLMNotConfigured(RuntimeError):
    pass


def model_name() -> str:
    return os.getenv("GROQ_MODEL", DEFAULT_MODEL)


def is_configured() -> bool:
    return bool(os.getenv("GROQ_API_KEY"))


def get_client():
    if not is_configured():
        raise LLMNotConfigured("Set GROQ_API_KEY in .env (copy .env.example) to use the AI features.")
    from groq import Groq

    return Groq(api_key=os.environ["GROQ_API_KEY"])
