"""Load `.env` without exporting secrets into logs or git."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parents[2]


def load_env() -> None:
    load_dotenv(_ROOT / ".env")
