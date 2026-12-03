@echo off
rem Builds dist\OhMyTask.exe. Bump VERSION in dart.py first (date + number, e.g. 2026.12.01.02).
cd /d "%~dp0"
python -m pip install -q pyinstaller pystray pillow openpyxl
python make_icons.py
python -m PyInstaller --noconfirm --onefile --noconsole --name OhMyTask --icon favicon.ico --hidden-import xlreport ^
  --exclude-module numpy --exclude-module PIL._avif --exclude-module PIL.AvifImagePlugin ^
  --add-data "dart.html;." --add-data "logo.svg;." --add-data "logo-64.png;." --add-data "favicon.ico;." ^
  launcher.py
echo.
echo Built dist\OhMyTask.exe
