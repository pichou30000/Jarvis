"""Outils que Jarvis peut appeler (exécutés côté serveur, chez toi)."""

from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from . import config
from .memory import Memory

# Codes météo WMO -> description en français (https://open-meteo.com/en/docs)
WEATHER_CODES = {
    0: "ciel dégagé", 1: "plutôt dégagé", 2: "partiellement nuageux", 3: "couvert",
    45: "brouillard", 48: "brouillard givrant",
    51: "bruine légère", 53: "bruine", 55: "bruine forte",
    61: "pluie légère", 63: "pluie", 65: "forte pluie",
    66: "pluie verglaçante", 67: "forte pluie verglaçante",
    71: "neige légère", 73: "neige", 75: "forte neige", 77: "grains de neige",
    80: "averses légères", 81: "averses", 82: "fortes averses",
    85: "averses de neige", 86: "fortes averses de neige",
    95: "orage", 96: "orage avec grêle", 99: "orage violent avec grêle",
}

TOOLS = [
    {
        "name": "get_time",
        "description": "Donne la date et l'heure actuelles. Utilise-le dès qu'on te demande l'heure, la date ou le jour.",
        "input_schema": {
            "type": "object",
            "properties": {
                "timezone": {
                    "type": "string",
                    "description": "Fuseau IANA, ex. 'Europe/Paris' ou 'America/New_York'. Facultatif.",
                }
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_weather",
        "description": "Donne la météo actuelle et les prévisions sur 3 jours pour une ville.",
        "input_schema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "Nom de la ville. Facultatif : ville par défaut sinon."}
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "remember",
        "description": (
            "Enregistre un fait durable sur l'utilisateur (préférences, proches, habitudes, projets). "
            "Utilise-le quand l'utilisateur te demande de retenir quelque chose, ou quand il partage "
            "une information personnelle utile pour plus tard."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"fact": {"type": "string", "description": "Le fait, formulé en une phrase autonome."}},
            "required": ["fact"],
            "additionalProperties": False,
        },
    },
    {
        "name": "recall",
        "description": "Cherche dans les souvenirs enregistrés. Laisse 'query' vide pour tout lister.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Mots-clés à chercher."}},
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "forget",
        "description": "Supprime un souvenir par son numéro (#id), quand l'utilisateur le demande ou qu'il est faux.",
        "input_schema": {
            "type": "object",
            "properties": {"id": {"type": "integer", "description": "Numéro du souvenir."}},
            "required": ["id"],
            "additionalProperties": False,
        },
    },
]

# Outil serveur d'Anthropic : la recherche web s'exécute chez Anthropic, sans clé supplémentaire.
WEB_SEARCH_TOOL = {"type": "web_search_20260209", "name": "web_search", "max_uses": 5}

TOOL_LABELS = {
    "get_time": "Je regarde l'heure",
    "get_weather": "Je consulte la météo",
    "remember": "Je mémorise",
    "recall": "Je fouille ma mémoire",
    "forget": "J'oublie",
    "web_search": "Je cherche sur le web",
}


class ToolError(Exception):
    pass


def _validate(name: str, args: object) -> dict:
    """Vérifie l'entrée d'un outil contre son schéma (les entrées en streaming ne sont pas validées par l'API)."""
    if not isinstance(args, dict):
        raise ToolError("Entrée invalide : un objet JSON est attendu.")
    schema = next((t["input_schema"] for t in TOOLS if t["name"] == name), None)
    if schema is None:
        raise ToolError(f"Outil inconnu : {name}")
    props = schema["properties"]
    for key in schema["required"]:
        if key not in args:
            raise ToolError(f"Paramètre manquant : {key}")
    for key, value in args.items():
        if key not in props:
            raise ToolError(f"Paramètre inconnu : {key}")
        expected = props[key]["type"]
        if expected == "string" and not isinstance(value, str):
            raise ToolError(f"'{key}' doit être une chaîne.")
        if expected == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
            raise ToolError(f"'{key}' doit être un entier.")
    return args


def get_time(timezone: str | None = None) -> str:
    tz_name = timezone or config.TIMEZONE
    try:
        tz = ZoneInfo(tz_name)
    except Exception as exc:
        raise ToolError(f"Fuseau horaire inconnu : {tz_name}") from exc
    now = datetime.now(tz)
    jours = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
            "août", "septembre", "octobre", "novembre", "décembre"]
    return (f"{jours[now.weekday()]} {now.day} {mois[now.month - 1]} {now.year}, "
            f"{now:%H:%M} ({tz_name})")


def get_weather(city: str | None = None, http: httpx.Client | None = None) -> str:
    city = (city or config.DEFAULT_CITY).strip()
    client = http or httpx.Client(timeout=10)
    try:
        geo = client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "fr"},
        ).json()
        if not geo.get("results"):
            raise ToolError(f"Ville introuvable : {city}")
        place = geo["results"][0]
        data = client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto",
                "forecast_days": 3,
            },
        ).json()
    except httpx.HTTPError as exc:
        raise ToolError(f"Service météo injoignable : {exc}") from exc
    finally:
        if http is None:
            client.close()

    cur = data["current"]
    lines = [
        f"{place['name']} ({place.get('country', '')}) maintenant : "
        f"{WEATHER_CODES.get(cur['weather_code'], 'temps inconnu')}, {cur['temperature_2m']:.0f}°C "
        f"(ressenti {cur['apparent_temperature']:.0f}°C), vent {cur['wind_speed_10m']:.0f} km/h, "
        f"humidité {cur['relative_humidity_2m']}%."
    ]
    daily = data["daily"]
    for i, day in enumerate(daily["time"]):
        rain = daily.get("precipitation_probability_max", [None] * 3)[i]
        rain_txt = f", pluie {rain}%" if rain is not None else ""
        lines.append(
            f"{day} : {WEATHER_CODES.get(daily['weather_code'][i], '?')}, "
            f"{daily['temperature_2m_min'][i]:.0f}–{daily['temperature_2m_max'][i]:.0f}°C{rain_txt}"
        )
    return "\n".join(lines)


def run_tool(name: str, args: object, memory: Memory) -> str:
    """Exécute un outil et renvoie un texte. Lève ToolError en cas d'échec."""
    args = _validate(name, args)
    if name == "get_time":
        return get_time(args.get("timezone"))
    if name == "get_weather":
        return get_weather(args.get("city"))
    if name == "remember":
        entry = memory.add(args["fact"])
        return f"Souvenir #{entry['id']} enregistré : {entry['fact']}"
    if name == "recall":
        found = memory.search(args.get("query", ""))
        if not found:
            return "Aucun souvenir correspondant."
        return "\n".join(f"#{f['id']} : {f['fact']}" for f in found)
    if name == "forget":
        if memory.remove(args["id"]):
            return f"Souvenir #{args['id']} supprimé."
        raise ToolError(f"Aucun souvenir #{args['id']}.")
    raise ToolError(f"Outil inconnu : {name}")
