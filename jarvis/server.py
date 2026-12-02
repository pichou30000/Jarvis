"""Serveur web de Jarvis (FastAPI)."""

import hmac

import anthropic
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .agent import Jarvis, sse

STATIC = config.ROOT / "static"

app = FastAPI(title="Jarvis")
_jarvis: Jarvis | None = None


def jarvis() -> Jarvis:
    global _jarvis
    if _jarvis is None:
        _jarvis = Jarvis()
    return _jarvis


def check_password(x_jarvis_password: str = Header(default="")) -> None:
    if config.PASSWORD and not hmac.compare_digest(x_jarvis_password, config.PASSWORD):
        raise HTTPException(status_code=401, detail="Mot de passe incorrect")


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def get_config() -> dict:
    return {"password_required": bool(config.PASSWORD), "user_name": config.USER_NAME}


@app.post("/api/chat", dependencies=[Depends(check_password)])
def chat(req: ChatRequest) -> StreamingResponse:
    text = req.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message vide")
    j = jarvis()
    conv = j.get_conversation(req.conversation_id)

    def events():
        yield sse({"type": "start", "conversation_id": conv.id})
        try:
            for event in j.chat(conv, text):
                yield sse(event)
        except anthropic.AuthenticationError:
            yield sse({"type": "error", "message": "Clé API Anthropic invalide ou absente (voir le fichier .env)."})
        except anthropic.RateLimitError:
            yield sse({"type": "error", "message": "Trop de requêtes, réessaie dans un instant."})
        except anthropic.APIStatusError as exc:
            yield sse({"type": "error", "message": f"Erreur de l'API Claude ({exc.status_code})."})
        except anthropic.APIConnectionError:
            yield sse({"type": "error", "message": "Impossible de joindre l'API Claude. Vérifie ta connexion."})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/memory", dependencies=[Depends(check_password)])
def list_memory() -> list[dict]:
    return jarvis().memory.all()


@app.delete("/api/memory/{fact_id}", dependencies=[Depends(check_password)])
def delete_memory(fact_id: int) -> dict:
    if not jarvis().memory.remove(fact_id):
        raise HTTPException(status_code=404, detail="Souvenir introuvable")
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
