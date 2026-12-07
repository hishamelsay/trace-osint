@echo off
REM ===========================================================
REM  TRACE OSINT - شغّل الموقع / start the site
REM  Windows: double-click this file.
REM  ويندوز: دوس دبل كليك على الملف ده.
REM ===========================================================
setlocal
cd /d "%~dp0"

REM --- لو الملف اتنادى عشان يفتح المتصفح بس / browser waiter pass ---
if /i "%~1"=="--open" goto open_when_ready

REM --- 1) بايثون موجود؟ / is Python there? ---
set "PY="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python --version >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo.
  echo [!] Python is not installed, or it is not on PATH.
  echo     Install Python 3.11 or newer from https://www.python.org/downloads/
  echo     and tick "Add python.exe to PATH" during the setup.
  echo.
  echo [!] بايثون مش متسطّب أو مش على الـPATH.
  echo     نزّل بايثون 3.11 أو أحدث من https://www.python.org/downloads/
  echo     وعلّم على "Add python.exe to PATH" وقت التسطيب.
  echo.
  pause
  exit /b 1
)

REM --- 2) افتح المتصفح أول ما السيرفر يرد / open the browser when it answers ---
start "TRACE-open" /b "%~f0" --open

REM --- 3) شغّل السيرفر (أول تشغيل بينزّل كل حاجة لوحده) / run the server ---
%PY% scripts\run_local.py
if errorlevel 1 (
  echo.
  echo [!] The server stopped with an error. The message above says why.
  echo [!] السيرفر وقف بخطأ، والرسالة اللي فوق بتقول السبب.
  pause
)
exit /b 0

:open_when_ready
REM يستنى لحد ما السيرفر يرد، وبعدين يفتح المتصفح / wait, then open it
set /a tries=0
:wait_loop
set /a tries+=1
curl -s -o nul -m 2 http://127.0.0.1:8000/api/health
if not errorlevel 1 (
  start "" http://127.0.0.1:8000/
  exit /b 0
)
if %tries% GEQ 240 exit /b 0
ping -n 2 127.0.0.1 >nul
goto wait_loop
