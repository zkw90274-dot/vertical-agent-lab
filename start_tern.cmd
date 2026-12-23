@echo off
setlocal
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [start_tern] Missing %CD%\.venv\Scripts\python.exe
  echo Create the virtual environment first, for example:
  echo   py -3.11 -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -r requirements-all.txt
  pause
  exit /b 1
)

"%PY%" -c "import tern_sdk" >nul 2>nul
if errorlevel 1 (
  echo [start_tern] tern-sdk is not installed in .venv.
  echo Run: .venv\Scripts\python.exe -m pip install -r requirements-ui.txt
  pause
  exit /b 1
)

where tern >nul 2>nul
if errorlevel 1 (
  if exist "%LOCALAPPDATA%\Programs\Tern\tern.com" (
    set "TERN=%LOCALAPPDATA%\Programs\Tern\tern.com"
  ) else (
    if exist "%LOCALAPPDATA%\Programs\Tern\tern.exe" (
      set "TERN=%LOCALAPPDATA%\Programs\Tern\tern.exe"
    ) else (
      echo [start_tern] Tern was not found on PATH or in %%LOCALAPPDATA%%\Programs\Tern.
      echo Install Tern 1.0.0 first: https://github.com/stencil-hq/tern
      pause
      exit /b 1
    )
  )
)

if defined TERN (
  start "" "%TERN%" -e ".venv\Scripts\python.exe real_datasheet_qa\tern_app.py"
) else (
  start "" tern -e ".venv\Scripts\python.exe real_datasheet_qa\tern_app.py"
)
endlocal
