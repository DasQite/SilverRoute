@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" goto deps
py -3.12 -m venv .venv
if errorlevel 1 python -m venv .venv
if errorlevel 1 goto failed
:deps
if not exist ".venv\ready.txt" goto install
".venv\Scripts\python.exe" -c "import tzdata" >nul 2>nul
if not errorlevel 1 goto start
:install
".venv\Scripts\python.exe" -m pip install -r requirements-local.txt
if errorlevel 1 goto failed
echo 1 > .venv\ready.txt
:start
".venv\Scripts\python.exe" local.py %*
if errorlevel 1 goto run_error
exit /b 0
:run_error
echo Скопируйте сообщение об ошибке выше. Настройки и базу удалять не нужно.
pause
exit /b 1
:failed
echo Проверьте, что установлен Python 3.12 x64. При первой установке нужен интернет.
pause
exit /b 1
