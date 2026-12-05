"""One live Context.dev call. Costs credits — do not loop.

    python scripts/prove_context_dev.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from genio_notes_glean.transcription import (  # noqa: E402
    ASSEMBLYAI_DOCS,
    discover_transcription_api,
)


def main() -> int:
    data = discover_transcription_api()
    print(json.dumps({"docs_url": ASSEMBLYAI_DOCS, "extracted": data}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
