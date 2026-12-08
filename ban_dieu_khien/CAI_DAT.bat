@echo off
title Cai dat Ban dieu khien
set "SRC=%~dp0"
set "DEST=%LOCALAPPDATA%\BanDieuKhien"
set "PY=python"

echo.
echo  ===== CAI DAT BAN DIEU KHIEN =====
echo.

rem --- 1. Kiem tra Python (lenh "python" gia cua Microsoft Store se bao loi o day)
%PY% -c "import sys" >nul 2>nul && goto copy
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe" & goto copy
echo  May chua co Python. Dang tu cai Python (1-2 phut). Neu Windows hoi quyen thi bam YES.
winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe" & goto copy
echo.
echo  Khong tu cai duoc Python. Trinh duyet se mo trang tai Python:
echo  1. Tai ban Windows, chay file cai, NHO TICH o "Add python.exe to PATH".
echo  2. Cai xong, bam dup lai file CAI_DAT.bat nay.
start "" https://www.python.org/downloads/
pause
exit /b

:copy
rem --- tat ban cu dang chay (neu co) de ban moi chay dung code moi
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -like '*ban_dieu_khien.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul
timeout /t 2 /nobreak >nul
rem --- 2. Chep chuong trinh vao %LOCALAPPDATA%\BanDieuKhien
if /i "%SRC%"=="%DEST%\" goto shortcut
if not exist "%DEST%" mkdir "%DEST%"
rem chep moi tep cua chuong trinh (ca tep moi them sau nay) va tien ich Chrome lay so lieu Claude
for %%f in ("%SRC%*.py" "%SRC%*.html" "%SRC%*.js" "%SRC%*.bat" "%SRC%*.txt") do copy /y "%%~f" "%DEST%\" >nul
if exist "%SRC%tien_ich_chrome" xcopy /e /i /y /q "%SRC%tien_ich_chrome" "%DEST%\tien_ich_chrome" >nul

:shortcut
rem --- 3. Loi tat tren man hinh nen
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Ban dieu khien.lnk');$s.TargetPath='%DEST%\CHAY_BAN_DIEU_KHIEN.bat';$s.WorkingDirectory='%DEST%';$s.WindowStyle=7;$s.Save()" >nul 2>nul

rem --- 4. Chay (tu bat che do chay cung Windows, mo trang ket noi dien thoai)
powershell -NoProfile -Command "Start-Process '%PY%' -ArgumentList '-X','utf8','ban_dieu_khien.py','--im','--cai-dat' -WorkingDirectory '%DEST%' -WindowStyle Hidden"
echo.
echo  Da cai xong! Trinh duyet se mo trang "Ket noi dien thoai".
echo  Quet ma QR bang camera dien thoai (cung Wi-Fi) la dung duoc.
echo  Bieu tuong hinh thoi o khay he thong (goc phai thanh tac vu): bam de mo lai trang.
echo.
timeout /t 8 /nobreak >nul
