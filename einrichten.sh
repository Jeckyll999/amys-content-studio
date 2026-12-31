#!/bin/zsh
# Content Studio – Einrichtung für macOS (Gegenstück zu einrichten.ps1)
# Aufruf im Studio-Ordner:  zsh einrichten.sh
# Mehrfach ausführen ist unschädlich: Fertiges wird übersprungen.
set -e
ROOT="${0:A:h}"
cd "$ROOT"
export HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 PYTHONIOENCODING=utf-8

schritt() { echo; echo "== $1"; }
ok() { echo "   OK  $1"; }

schritt "Programme prüfen"
command -v node >/dev/null || { echo "Node.js fehlt (brew install node)"; exit 1; }
command -v ffmpeg >/dev/null || { echo "ffmpeg fehlt (brew install ffmpeg)"; exit 1; }
command -v uv >/dev/null || [ -x "$HOME/.local/bin/uv" ] || { echo "uv fehlt (brew install uv)"; exit 1; }
UV="$(command -v uv || echo $HOME/.local/bin/uv)"
ok "Node $(node --version), ffmpeg, uv vorhanden"

schritt "Python-Umgebung (.venv)"
VPY="$ROOT/.venv/bin/python"
[ -x "$VPY" ] || "$UV" venv --python 3.12 .venv
if ! "$VPY" -c "import torch" 2>/dev/null; then
  echo "   …   PyTorch – großer Download"
  "$UV" pip install --python "$VPY" torch==2.11.0 torchaudio==2.11.0
fi
echo "   …   weitere Pakete"
grep -v -E '^(winrt|pyreadline3)' _einrichtung/requirements.txt > .venv/requirements-mac.txt
"$UV" pip install --python "$VPY" -r .venv/requirements-mac.txt
ok "Python-Pakete installiert"

schritt "HyperFrames (Render)"
[ -x node_modules/.bin/hyperframes ] || npm ci --no-audit --no-fund --loglevel=error
node_modules/.bin/hyperframes telemetry disable >/dev/null
ok "Telemetrie aus"
node_modules/.bin/hyperframes browser ensure && ok "Render-Browser bereit" || echo "   !!  Render-Browser wird beim ersten Rendern erneut versucht"

schritt "Ordner und Bibliothek"
mkdir -p "raw footage" projects export references
if [ ! -f .env ]; then
  printf '# Kostenloser Schlüssel für die B-Roll-Suche: https://pixabay.com/api/docs/ (Konto anlegen, Schlüssel steht dort)\nPIXABAY_API_KEY=\n' > .env
  echo "   !!  .env angelegt – für B-Roll-Suche den eigenen Pixabay-Schlüssel eintragen"
fi
"$VPY" -m pipeline library | head -1 >/dev/null || true
ok "Soundeffekte übernommen"
# Freistellungsmodell (U²-Net, 168 MB): im GitHub-Repo nicht enthalten, Prüfsumme wird kontrolliert
if "$VPY" -c "from pipeline import cutout; cutout.ensure_model(True)"; then ok "Freistellungsmodell bereit"
else echo "   !!  Freistellungsmodell konnte nicht geladen werden – Einrichtung später erneut starten"; fi

schritt "Claude-Code-Skill video-schnitt"
DST="$HOME/.claude/skills/video-schnitt"
if [ ! -d _einrichtung/skill/video-schnitt ]; then ok "liegt schon in diesem Ordner"; else
if [ -d "$DST" ]; then mv "$DST" "$DST.sicherung-$(date +%Y%m%d-%H%M%S)"; fi
mkdir -p "$DST"
cp -R _einrichtung/skill/video-schnitt/. "$DST/"
# Windows-Befehle in Mac-Befehle umschreiben und Studio-Pfad eintragen
find "$DST" -name '*.md' -print0 | while IFS= read -r -d '' f; do
  "$VPY" - "$f" "$ROOT" <<'PY'
import sys, pathlib
p, root = pathlib.Path(sys.argv[1]), sys.argv[2]
t = p.read_text(encoding="utf-8")
for a, b in [
    ("Set-Location {{STUDIO}}; $env:PYTHONIOENCODING='utf-8'; .\\.venv\\Scripts\\python.exe",
     "cd '{{STUDIO}}' && PYTHONIOENCODING=utf-8 .venv/bin/python"),
    (".\\.venv\\Scripts\\python.exe", ".venv/bin/python"),
    (".venv\\Scripts\\python.exe", ".venv/bin/python"),
]:
    t = t.replace(a, b)
t = t.replace("{{STUDIO}}", root)
p.write_text(t, encoding="utf-8")
PY
done
ok "Skill installiert: $DST"
fi

schritt "Vorschau in der Claude-App"
mkdir -p .claude
cat > .claude/launch.json <<EOF
{
  "version": "0.0.1",
  "configurations": [
    {
      "name": "design-board",
      "runtimeExecutable": "$VPY",
      "runtimeArgs": ["$ROOT/start_board.py", "--no-browser"],
      "port": 8765
    }
  ]
}
EOF
ok ".claude/launch.json angelegt"

schritt "Kurztest"
"$VPY" -c "import torch, cv2, onnxruntime, fastapi; print('   Apple-GPU (MPS) nutzbar:', torch.backends.mps.is_available())"
"$VPY" -m pipeline --help >/dev/null
ok "Pipeline startet"
echo; echo "Fertig!"
