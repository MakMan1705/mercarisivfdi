@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo ==========================================
echo       Сборка MercariRF.exe
echo ==========================================
where python >nul 2>nul
if errorlevel 1 (
  echo [ОШИБКА] Python не найден. Установите Python 3.10+ с python.org и включите Add Python to PATH.
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe (
  echo [1/4] Создание виртуального окружения...
  python -m venv .venv || goto :fail
)
echo [2/4] Установка PyInstaller...
.venv\Scripts\python.exe -m pip install --upgrade pip || goto :fail
.venv\Scripts\python.exe -m pip install --upgrade pyinstaller || goto :fail
echo [3/4] Проверка тестов...
.venv\Scripts\python.exe -m unittest discover -s tests || goto :fail
echo [4/4] Сборка приложения...
.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --name MercariRF --add-data "static;static" launcher.py || goto :fail
echo.
echo [ГОТОВО] Файл создан: %CD%\dist\MercariRF.exe
start "" "%CD%\dist"
pause
exit /b 0
:fail
echo.
echo [ОШИБКА] Сборка не завершена. Проверьте сообщения выше.
pause
exit /b 1
