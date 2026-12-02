"""Mémoire à long terme de Jarvis : une liste de faits stockée dans un fichier JSON."""

import json
import threading
from datetime import datetime
from pathlib import Path


class Memory:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []

    def _write(self, facts: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def all(self) -> list[dict]:
        with self._lock:
            return self._read()

    def add(self, fact: str) -> dict:
        fact = fact.strip()
        with self._lock:
            facts = self._read()
            for existing in facts:
                if existing["fact"].lower() == fact.lower():
                    return existing
            next_id = max((f["id"] for f in facts), default=0) + 1
            entry = {"id": next_id, "fact": fact, "added": datetime.now().isoformat(timespec="seconds")}
            facts.append(entry)
            self._write(facts)
            return entry

    def remove(self, fact_id: int) -> bool:
        with self._lock:
            facts = self._read()
            kept = [f for f in facts if f["id"] != fact_id]
            if len(kept) == len(facts):
                return False
            self._write(kept)
            return True

    def search(self, query: str) -> list[dict]:
        words = [w for w in query.lower().split() if len(w) > 2]
        facts = self.all()
        if not words:
            return facts
        return [f for f in facts if any(w in f["fact"].lower() for w in words)]

    def as_prompt(self) -> str:
        facts = self.all()
        if not facts:
            return "(aucun souvenir enregistré pour l'instant)"
        return "\n".join(f"- [#{f['id']}] {f['fact']}" for f in facts)
