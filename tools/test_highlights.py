"""Prüft die automatischen Hervorhebungs-Regeln an einem deutschen Beispieltext (ohne Audio).

Aufruf: .venv\\Scripts\\python.exe tools\\test_highlights.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.highlights import find_bullets, find_keywords, find_zooms  # noqa: E402

TEXT = ("Heute zeige ich dir drei Tipps für mehr Reichweite auf Instagram. "
        "Tipp Nummer eins: Die ersten drei Sekunden entscheiden alles. "
        "Viele machen hier den größten Fehler und fangen mit einer Begrüßung an. "
        "Zweitens, poste regelmäßig, am besten jeden Tag zur gleichen Uhrzeit. "
        "Der dritte Tipp ist ganz einfach: Antworte auf jeden Kommentar. "
        "Damit habe ich meine Reichweite in 30 Tagen verdoppelt.")

words, t = [], 0.0
for k, tok in enumerate(TEXT.split()):
    d = 0.12 + 0.045 * len(tok)
    words.append({"i": k, "text": tok, "start": round(t, 2), "end": round(t + d, 2), "filler": False})
    t += d + (0.35 if tok.endswith((".", ":")) else 0.06)

bullets = find_bullets(words)
keywords = find_keywords(words)
zooms = find_zooms(words, bullets, keywords)
span = lambda it: " ".join(w["text"] for w in words[it["from"]:it["to"] + 1])  # noqa: E731
print("Bullet Points:")
for b in bullets:
    print(f"  {b['number']}. {b['text']!r:55s} <- {span(b)!r}")
print("Schlüsselwörter:", ", ".join(words[k["from"]]["text"] for k in keywords))
print("Zooms:")
for z in zooms:
    print(f"  {words[z['from']]['start']:5.1f}s  {span(z)!r}")
assert [b["number"] for b in bullets] == [1, 2, 3], "Aufzählung 1-3 nicht erkannt"
print("OK")
