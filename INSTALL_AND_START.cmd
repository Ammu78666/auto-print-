@echo off
setlocal EnableExtensions EnableDelayedExpansion
title AMANATH Print Pro V4 Simplex Fix Installer
set "TARGET=C:\privacy_first_print_system_starter\privacy_print_starter"
echo.
echo  AMANATH.ai - Print Pro V4 Simplex Fix
echo  Target: %TARGET%
echo.
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":8787" ^| findstr "LISTENING"') do set "PID=%%P"
if defined PID (
 echo Port 8787 is already in use by PID %PID%.
 echo Stop the existing server with Ctrl+C in its Command Prompt, then run this installer again.
 pause
 exit /b 2
)
where py >nul 2>&1
if errorlevel 1 (echo Python launcher not found. Install Python 3.12 x64 and retry.& pause& exit /b 3)
py -3.12 -c "import sys; assert sys.version_info[:2]==(3,12)" >nul 2>&1
if errorlevel 1 (echo Python 3.12 was not found. Install Python 3.12 x64 and retry.& pause& exit /b 3)
set "STAGE=%~dp0"
set "STAGE=%STAGE:~0,-1%"
py -3.12 -m compileall -q "%STAGE%\app.py"
if errorlevel 1 (echo Source validation failed. Existing installation was not changed.& pause& exit /b 4)
if exist "%TARGET%\.env" copy /Y "%TARGET%\.env" "%TEMP%\amanath_existing.env" >nul
if exist "%TARGET%" (
 for /f %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%T"
 set "BACKUP=%TARGET%_backup_!STAMP!"
 echo Creating a non-destructive backup at !BACKUP!
 robocopy "%TARGET%" "!BACKUP!" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1 /XJ >nul
 if errorlevel 8 (echo Backup failed. Existing project was not changed.& pause& exit /b 5)
 echo Backup completed. Original project folder will remain in place.
) else (
 mkdir "%TARGET%" 2>nul
)
xcopy "%STAGE%\*" "%TARGET%\" /E /I /H /Y >nul
if errorlevel 1 (echo Copy failed. Restore backup before retrying.& pause& exit /b 6)
if exist "%TEMP%\amanath_existing.env" (
 copy /Y "%TEMP%\amanath_existing.env" "%TARGET%\.env" >nul
 del "%TEMP%\amanath_existing.env" >nul 2>&1
)
if not exist "%TARGET%\.env" (
 powershell -NoProfile -ExecutionPolicy Bypass -Command "$sec=Read-Host 'Create private admin PIN (12+ characters)' -AsSecureString; $ptr=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec); $rng=$null; try { $pin=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr); if($pin.Length -lt 12){throw 'PIN must be at least 12 characters'}; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); $bytes=New-Object byte[] 32; $rng.GetBytes($bytes); $secret=([BitConverter]::ToString($bytes)).Replace('-','').ToLowerInvariant(); @('UPI_ID=9346808926-7@ybl','SHOP_NAME=My Print Shop',('ADMIN_PIN='+$pin),('APP_SECRET='+$secret),'PRICE_PER_PAGE=2','PRINTER_NAME=HP LaserJet Pro MFP 4101 4102 4103 4104 PCL-6 (V4) (Network)','PRINTER_IP=192.168.29.19','MAX_PAGES=100','MAX_UPLOAD_MB=25','JOB_TTL_SECONDS=3600','COOKIE_SECURE=0') | Set-Content -LiteralPath '%TARGET%\.env' -Encoding ASCII } finally { if($rng){$rng.Dispose()}; if($ptr -ne [IntPtr]::Zero){[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)} }"
 if errorlevel 1 (echo Secure admin configuration failed. Existing backup is retained.& pause& exit /b 7)
)
cd /d "%TARGET%"
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if errorlevel 1 (echo Virtual environment creation failed.& pause& exit /b 8)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (echo Package installation failed. Your project files and backup are retained.& pause& exit /b 9)
echo.
echo Starting AMANATH.ai Print Pro V4...
echo Customer: http://127.0.0.1:8787
echo Admin:    http://127.0.0.1:8787/admin
echo Press Ctrl+C to stop the server.
".venv\Scripts\python.exe" app.py
pause
