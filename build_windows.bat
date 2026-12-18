@echo off
REM Genera l'app per a Windows i, si hi ha Inno Setup, l'installador.
REM Executa-ho en un PC amb Windows des d'aquesta carpeta: build_windows.bat
cd /d "%~dp0"
py -3 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
pyinstaller --noconfirm --clean --windowed --name "Desfilming Backup" ^
  --icon "%CD%\app\icon.png" ^
  --add-data "%CD%\app\ui;ui" ^
  --add-data "%CD%\app\icon.png;." ^
  --hidden-import pystray._win32 ^
  --paths app ^
  app\main.py
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" (
  "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" packaging\installer.iss
  echo Fet: Desfilming-Backup-Windows-Setup.exe
) else (
  echo Fet: carpeta dist\Desfilming Backup. Installa Inno Setup 6 per generar l'installador.
)
