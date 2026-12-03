@echo off
cd /d "%~dp0"
echo Dang chay Claude Meter... (dong cua so nay de tat)
python claude_meter.py
if errorlevel 1 py claude_meter.py
pause
