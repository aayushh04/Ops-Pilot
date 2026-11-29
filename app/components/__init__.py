"""Shared Streamlit widgets. The UI layer stays thin: all logic lives in opspilot.core."""

import sys
from pathlib import Path

# Make the project root importable when Streamlit runs app/Home.py directly.
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
