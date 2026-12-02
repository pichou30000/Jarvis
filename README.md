# Jarvis

Assistant personnel web, en français, basé sur Claude. On lui parle au micro ou par écrit, il répond à voix haute, se souvient de ce qu'on lui apprend et peut donner l'heure, la météo ou chercher sur le web.

![Aperçu](docs/apercu.png)

## Ce qu'il sait faire

- **Discuter** en streaming : la réponse s'affiche pendant qu'elle s'écrit.
- **Écouter et parler** : reconnaissance vocale et voix française du navigateur. Clique sur 🎙️ ou maintiens la barre Espace. Le bouton 🔊 coupe la voix.
- **Se souvenir** : « Retiens que ma sœur s'appelle Léa ». Les souvenirs sont dans `data/memory.json` et visibles via le bouton 🧠, où tu peux aussi les supprimer.
- **Outils** : heure (n'importe quel fuseau), météo sur 3 jours (Open-Meteo, sans clé), recherche web (outil intégré de Claude).

## Installation

Il te faut Python 3.10 ou plus récent et une clé API Anthropic ([console.anthropic.com](https://console.anthropic.com/settings/keys)).

```bash
git clone https://github.com/pichou30000/Jarvis.git
cd Jarvis
python -m venv .venv
# Windows : .venv\Scripts\activate    macOS/Linux : source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows : copy .env.example .env
```

Ouvre `.env` et colle ta clé après `ANTHROPIC_API_KEY=`.

## Lancement

```bash
python -m jarvis
```

Le navigateur s'ouvre sur http://localhost:8000. Pour la voix, utilise **Chrome ou Edge** : Firefox ne gère pas la reconnaissance vocale. Le navigateur demandera l'accès au micro la première fois.

### Depuis ton téléphone (même réseau Wi-Fi)

1. Définis un mot de passe dans `.env` : `JARVIS_PASSWORD=...`
2. Lance `python -m jarvis --host 0.0.0.0`
3. Ouvre `http://<ip-de-ton-pc>:8000` sur le téléphone.

Le micro du téléphone n'est autorisé par le navigateur qu'en HTTPS ou sur `localhost`. Sur le réseau local, le chat marche mais la voix peut être bloquée. Un tunnel HTTPS (par exemple Tailscale ou Cloudflare Tunnel) règle ce point.

## Réglages (`.env`)

| Variable | Rôle | Défaut |
|---|---|---|
| `ANTHROPIC_API_KEY` | Ta clé API | (obligatoire) |
| `JARVIS_USER_NAME` | Ton prénom, pour que Jarvis s'adresse à toi | vide |
| `JARVIS_CITY` | Ville par défaut pour la météo | `Paris` |
| `JARVIS_TIMEZONE` | Fuseau horaire | `Europe/Paris` |
| `JARVIS_EFFORT` | `low` (rapide, idéal à l'oral), `medium`, `high` | `low` |
| `JARVIS_MODEL` | Modèle Claude | `claude-opus-5-5` |
| `JARVIS_PASSWORD` | Protège l'accès si Jarvis est ouvert au réseau | vide |

## Organisation du code

```
jarvis/
  agent.py    boucle de conversation avec Claude (streaming, outils, prompt système)
  tools.py    outils : heure, météo, mémoire + recherche web
  memory.py   mémoire à long terme (JSON)
  server.py   API FastAPI (/api/chat en flux SSE, /api/memory)
  config.py   lecture du .env
static/       interface web (HTML, CSS, JS)
tests/        tests hors ligne (Claude et la météo sont simulés)
```

Ajouter un outil : décris-le dans `TOOLS` (`tools.py`), puis gère son nom dans `run_tool`.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Bon à savoir

- Les conversations sont gardées en mémoire vive tant que le serveur tourne. Les souvenirs, eux, sont conservés sur le disque.
- Si un filtre de sécurité refuse une demande à tort, l'API la relance automatiquement sur un modèle de repli (`fallbacks="default"`).
- Le coût dépend de l'usage : chaque message est facturé par l'API Anthropic. Le prompt système est mis en cache pour réduire la facture.

## Prochaines étapes possibles

- Gmail et Google Agenda (lire les mails, créer des rendez-vous)
- Mot d'activation « Jarvis » en mode mains libres
- Voix plus naturelle (synthèse vocale dédiée)
- Historique des conversations sauvegardé
