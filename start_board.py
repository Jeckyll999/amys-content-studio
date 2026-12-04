"""Startet das Design Board von überall aus:

    .venv/Scripts/python.exe start_board.py   (im Studio-Ordner, oder mit vollem Pfad von überall)
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from board.__main__ import main  # noqa: E402

main()
