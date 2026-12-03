@echo off
setlocal
set "FLUTTER=D:\DevTools\flutter\bin\flutter.bat"
if not exist "%FLUTTER%" set "FLUTTER=flutter"
if exist "D:\DevTools\pub-cache" set "PUB_CACHE=D:\DevTools\pub-cache"
if exist "D:\DevTools\android-sdk" set "ANDROID_HOME=D:\DevTools\android-sdk"
if exist "D:\DevTools\jdk17" set "JAVA_HOME=D:\DevTools\jdk17"

echo [1/3] flutter analyze
call "%FLUTTER%" analyze --no-pub
if errorlevel 1 exit /b 1

echo [2/3] flutter test
call "%FLUTTER%" test
if errorlevel 1 exit /b 1

echo [3/3] desktop core sync gate
if exist "..\AKATIKITO_GEMINI\scripts\sync_core.py" (
  if exist "..\AKATIKITO_GEMINI\.venv\Scripts\python.exe" (
    "..\AKATIKITO_GEMINI\.venv\Scripts\python.exe" "..\AKATIKITO_GEMINI\scripts\sync_core.py" --check
  ) else (
    python "..\AKATIKITO_GEMINI\scripts\sync_core.py" --check
  )
  if errorlevel 1 exit /b 1
)

echo OK: mobile quality checks passed.
exit /b 0
