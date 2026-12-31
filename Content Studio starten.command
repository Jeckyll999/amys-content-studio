#!/bin/zsh
cd "${0:A:h}"
if [ ! -x .venv/bin/python ]; then echo "Bitte zuerst einrichten.sh ausführen."; read; exit 1; fi
.venv/bin/python start_board.py
