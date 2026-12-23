@echo off
cd /d "%~dp0"
python -m tools.console
if errorlevel 1 pause
