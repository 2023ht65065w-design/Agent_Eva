import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("AGENT_EVA_DB_PATH", str(APP_DIR / "agent_eva.db"))).expanduser()
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
SHARED_TOKEN = os.getenv("AGENT_EVA_SHARED_TOKEN", "")
