@echo off
chcp 65001 >nul
rem Сборка MercariRF.exe на Windows. Нужен Python 3.10+ (python.org, галочка "Add python.exe to PATH").
where python >nul 2>nul
if errorlevel 1 (
  echo Python не найден. Установите Python с python.org и запустите файл снова.
  pause
  exit /b 1
)
python -m venv .venv || goto :fail
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip || goto :fail
pip install pyinstaller || goto :fail
python -m unittest discover -s tests || goto :fail
pyinstaller --noconfirm --onefile --name MercariRF --add-data "static;static" launcher.py || goto :fail
echo.
echo Готово: dist\MercariRF.exe  (двойной щелчок запускает приложение в браузере)
pause
exit /b 0
:fail
echo Сборка не удалась, см. сообщения выше.
pause
exit /b 1
