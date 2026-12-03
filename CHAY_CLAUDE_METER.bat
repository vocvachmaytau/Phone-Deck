@echo off
title Claude Meter
set "APPDIR="
if exist "%~dp0claude_meter.py" set "APPDIR=%~dp0"
if defined APPDIR goto found
for /r "%USERPROFILE%\Downloads" %%f in (claude_meter.py) do if exist "%%f" if not defined APPDIR set "APPDIR=%%~dpf"
if defined APPDIR goto found
echo Khong tim thay claude_meter.py. Hay giai nen ClaudeMeter.zip vao thu muc Downloads.
pause
exit /b

:found
cd /d "%APPDIR%"
where pyw >nul 2>nul && (start "" pyw claude_meter.py & goto ok)
where pythonw >nul 2>nul && (start "" pythonw claude_meter.py & goto ok)
start "" /min py claude_meter.py
:ok
echo.
echo  Claude Meter dang chay an.
echo  Tim icon chu khi o goc phai thanh taskbar (bam mui ten ^ neu khong thay).
echo  Chuot phai vao icon de mo menu / thoat.
echo.
echo  Cua so nay tu dong sau 5 giay.
timeout /t 5 /nobreak >nul
