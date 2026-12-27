@echo off
chcp 65001 >nul
rem TURZX 屏境（作者 Niku）：生成 dist\TURZX 屏境\ 与压缩包。
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller || exit /b 1
python -m PyInstaller --noconfirm --clean --windowed --optimize 2 --name "TURZX 屏境" --icon assets\icon.ico ^
  --collect-data opencc --exclude-module PIL.AvifImagePlugin ^
  --add-data "web;web" --add-data "assets;assets" --add-data "tools;tools" --add-data "third_party;third_party" --add-data "codex-rejected-cas.pem;." ^
  --hidden-import tray --hidden-import pystray._win32 app.py || exit /b 1
for /f %%v in ('python -c "import version; print(version.VERSION)"') do set VER=%%v
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\TURZX 屏境' -DestinationPath 'dist\TURZX-Pinjing-%VER%-win64.zip'"
echo.
echo Pronto: dist\TURZX 屏境\TURZX 屏境.exe  e  dist\TURZX-Pinjing-%VER%-win64.zip
