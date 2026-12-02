"""Lance Jarvis : python -m jarvis"""

import argparse
import webbrowser
from threading import Timer

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Lance Jarvis")
    parser.add_argument("--host", default="127.0.0.1",
                        help="0.0.0.0 pour y accéder depuis ton téléphone (définis alors JARVIS_PASSWORD)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://localhost:{args.port}"
    print(f"\n  Jarvis est prêt : {url}\n")
    if not args.no_browser:
        Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("jarvis.server:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
