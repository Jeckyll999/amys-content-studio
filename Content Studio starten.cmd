@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Bitte zuerst einrichten.ps1 ausfuehren ^(siehe ANLEITUNG.md^).
  pause
  exit /b 1
)
".venv\Scripts\python.exe" start_board.py
