"""Configuration de Jarvis, lue depuis les variables d'environnement (ou un fichier .env)."""

import os
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Charge un fichier .env minimal (CLE=valeur) sans dépendance externe."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


ROOT = Path(__file__).resolve().parent.parent
_load_dotenv(ROOT / ".env")

MODEL = os.getenv("JARVIS_MODEL", "claude-opus-5-5")
# "low" garde les réponses rapides pour une conversation vocale ; monter à "medium"/"high" si besoin.
EFFORT = os.getenv("JARVIS_EFFORT", "low")
USER_NAME = os.getenv("JARVIS_USER_NAME", "")
DEFAULT_CITY = os.getenv("JARVIS_CITY", "Paris")
TIMEZONE = os.getenv("JARVIS_TIMEZONE", "Europe/Paris")
DATA_DIR = Path(os.getenv("JARVIS_DATA_DIR", ROOT / "data"))
MEMORY_FILE = DATA_DIR / "memory.json"
# Mot de passe optionnel : à définir si Jarvis est accessible depuis un autre appareil.
PASSWORD = os.getenv("JARVIS_PASSWORD", "")
