@echo off
cd /d "%~dp0"
title Claude Meter

set "PY="
where pyw >nul 2>nul && set "PY=pyw"
if defined PY goto run
where pythonw >nul 2>nul && set "PY=pythonw"
if defined PY goto run
if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if defined PY goto run

echo.
echo  May chua co Python. Dang tu dong cai Python...
echo  Neu Windows hoi quyen thi bam YES. Doi 1-2 phut.
echo.
winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if defined PY goto run
where pyw >nul 2>nul && set "PY=pyw"
if defined PY goto run

echo.
echo  Khong tu cai duoc Python. Trinh duyet se mo trang tai Python:
echo  1. Tai ban Windows, chay file cai.
echo  2. NHO TICH o "Add python.exe to PATH" roi bam Install.
echo  3. Cai xong, bam dup lai file BAM_VAO_DAY nay.
start "" https://www.python.org/downloads/
pause
exit /b

:run
start "" "%PY%" claude_meter.py
echo.
echo  Claude Meter da chay! Trinh duyet se mo trang cai dat.
echo  Cua so nay tu dong sau vai giay.
timeout /t 3 /nobreak >nul
start "" http://localhost:8787/setup
timeout /t 2 /nobreak >nul
