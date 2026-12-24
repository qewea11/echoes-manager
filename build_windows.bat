@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set PY=python
if exist ".venv\Scripts\python.exe" (
    set PY=.venv\Scripts\python.exe
)

echo ==^> Сборка Echoes Manager для Windows...
"%PY%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "EchoesManager" ^
    --icon "assets\icon.ico" ^
    --add-data "assets;assets" ^
    main.py

if errorlevel 1 (
    echo [ОШИБКА] Сборка не удалась.
    exit /b 1
)

echo ==^> Готово! Файл: dist\EchoesManager.exe
endlocal
