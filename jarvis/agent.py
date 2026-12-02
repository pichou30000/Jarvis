"""Boucle de conversation de Jarvis avec Claude (streaming + outils)."""

import json
import uuid
from collections.abc import Iterator

import anthropic

from . import config
from .memory import Memory
from .tools import TOOL_LABELS, TOOLS, WEB_SEARCH_TOOL, ToolError, run_tool

SYSTEM_PROMPT = """Tu es Jarvis, l'assistant personnel de {user}. Tu parles français, avec un ton \
chaleureux, efficace et une pointe d'humour discret, comme un majordome brillant.

Tes réponses sont souvent lues à voix haute : sois bref et naturel (deux ou trois phrases \
en général), sans tableaux, sans titres et sans listes à puces sauf si on te les demande. \
Va droit au but.

Tu disposes d'outils : l'heure, la météo, la recherche web et une mémoire à long terme. \
Utilise l'outil adapté plutôt que de deviner une information qui change (heure, météo, actualité). \
Quand l'utilisateur partage un fait durable sur lui ou te demande de retenir quelque chose, \
enregistre-le avec l'outil remember. Ville par défaut : {city}. Fuseau horaire : {tz}.

Ce que tu sais déjà de l'utilisateur :
{memory}"""

MAX_TOOL_ROUNDS = 8


def _tool_defs() -> list[dict]:
    # eager_input_streaming : les entrées d'outils arrivent au fil de l'eau ; on les valide nous-mêmes.
    return [{**t, "eager_input_streaming": True} for t in TOOLS] + [WEB_SEARCH_TOOL]


class Conversation:
    def __init__(self, memory: Memory):
        self.id = uuid.uuid4().hex
        # Le prompt système est figé au début de la conversation pour profiter du cache.
        self.system = SYSTEM_PROMPT.format(
            user=config.USER_NAME or "l'utilisateur",
            city=config.DEFAULT_CITY,
            tz=config.TIMEZONE,
            memory=memory.as_prompt(),
        )
        self.messages: list[dict] = []


class Jarvis:
    def __init__(self, client: anthropic.Anthropic | None = None, memory: Memory | None = None):
        self.client = client or anthropic.Anthropic()
        self.memory = memory or Memory(config.MEMORY_FILE)
        self.conversations: dict[str, Conversation] = {}

    def get_conversation(self, conv_id: str | None) -> Conversation:
        if conv_id and conv_id in self.conversations:
            return self.conversations[conv_id]
        conv = Conversation(self.memory)
        self.conversations[conv.id] = conv
        return conv

    def _stream_once(self, conv: Conversation):
        """Un appel au modèle. Produit des évènements, puis renvoie le message final."""
        with self.client.beta.messages.stream(
            model=config.MODEL,
            max_tokens=64000,
            system=[{"type": "text", "text": conv.system, "cache_control": {"type": "ephemeral"}}],
            messages=conv.messages,
            tools=_tool_defs(),
            output_config={"effort": config.EFFORT},
            # Si un filtre de sécurité refuse à tort, l'API relance automatiquement sur un modèle de repli.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            for event in stream:
                if event.type == "text":
                    yield {"type": "text", "text": event.text}
                elif event.type == "content_block_start":
                    block = event.content_block
                    if block.type in ("tool_use", "server_tool_use"):
                        yield {"type": "tool", "name": block.name,
                               "label": TOOL_LABELS.get(block.name, block.name)}
            return stream.get_final_message()

    def chat(self, conv: Conversation, user_text: str) -> Iterator[dict]:
        """Envoie un message utilisateur et produit des évènements pour l'interface."""
        conv.messages.append({"role": "user", "content": user_text})
        json_retries = 0
        rounds = 0

        while True:
            try:
                response = yield from self._stream_once(conv)
            except ValueError:
                # JSON d'outil illisible en streaming : on relance une fois le même tour.
                json_retries += 1
                if json_retries > 2:
                    yield {"type": "error", "message": "Réponse du modèle illisible, réessaie."}
                    conv.messages.pop()
                    return
                continue
            json_retries = 0

            # On renvoie le contenu tel quel (y compris les blocs de réflexion) au tour suivant.
            conv.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                yield {"type": "text", "text": "Désolé, je ne peux pas répondre à cette demande."}
                break
            if response.stop_reason == "pause_turn":
                continue
            if response.stop_reason != "tool_use":
                break

            rounds += 1
            if rounds > MAX_TOOL_ROUNDS:
                yield {"type": "error", "message": "Trop d'appels d'outils d'affilée, j'arrête là."}
                break

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                try:
                    output, is_error = run_tool(block.name, block.input, self.memory), False
                except ToolError as exc:
                    output, is_error = f"Erreur : {exc}", True
                except Exception as exc:  # un outil défaillant ne doit pas planter la conversation
                    output, is_error = f"Erreur inattendue : {exc}", True
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": output, "is_error": is_error})
                if block.name in ("remember", "forget") and not is_error:
                    yield {"type": "memory"}
            conv.messages.append({"role": "user", "content": results})

        yield {"type": "done", "conversation_id": conv.id}


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
