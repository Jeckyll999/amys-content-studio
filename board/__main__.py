"""Startet das Design Board:  .venv\\Scripts\\python.exe -m board  ->  http://127.0.0.1:8765"""
import argparse
import webbrowser

import uvicorn


def main() -> None:
    ap = argparse.ArgumentParser(prog="board")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    url = f"http://127.0.0.1:{a.port}"
    print(f"Design Board läuft auf {url}  (beenden mit Strg+C)")
    if not a.no_browser:
        webbrowser.open(url)
    uvicorn.run("board.server:app", host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
