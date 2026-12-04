import os
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
CLOUD = os.getenv("ANUVADH_MODE", "local") == "cloud"
LANGUAGES = {"kn-IN", "te-IN", "en-IN", "hi-IN"}
SESSION_SECONDS = 30 * 60
MAX_TURNS = 50


def env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Set {name} in cloud mode.")
    return value
