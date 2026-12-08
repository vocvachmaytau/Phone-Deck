@echo off
cd /d "%~dp0"
set "PY=python"
%PY% -c "import sys" >nul 2>nul || if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
%PY% -c "import sys" >nul 2>nul || (
  echo  May chua co Python. Hay bam CAI_DAT.bat de cai.
  pause
  exit /b
)
rem Chay an. Neu dang chay roi, chuong trinh chi mo lai trang ket noi.
powershell -NoProfile -Command "Start-Process '%PY%' -ArgumentList '-X','utf8','ban_dieu_khien.py','--im' -WorkingDirectory '%~dp0.' -WindowStyle Hidden"
