#!/bin/bash
# Genera "Desfilming Backup.app" i un .dmg per instal·lar-lo.
# Executa-ho en un Mac des d'aquesta carpeta:  bash build_mac.sh
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pyinstaller --noconfirm --clean --windowed --name "Desfilming Backup" \
  --osx-bundle-identifier com.desfilming.backup \
  --icon "$PWD/app/icon.png" \
  --add-data "$PWD/app/ui:ui" \
  --add-data "$PWD/app/menubar.png:." \
  --hidden-import AppKit --hidden-import Foundation --hidden-import PyObjCTools.AppHelper \
  --paths app \
  app/main.py
# Mode clar/fosc automàtic i nom visible correcte
/usr/libexec/PlistBuddy -c "Add :NSRequiresAquaSystemAppearance bool false" "dist/Desfilming Backup.app/Contents/Info.plist" 2>/dev/null || true
rm -f "Desfilming-Backup-Mac.dmg"
# El .dmg porta l'app i una drecera a Aplicacions, per arrossegar-la d'una a l'altra
rm -rf dist/dmg && mkdir -p dist/dmg
cp -R "dist/Desfilming Backup.app" dist/dmg/
ln -s /Applications dist/dmg/Aplicacions
hdiutil create -volname "Desfilming Backup" -srcfolder dist/dmg \
  -ov -format UDZO "Desfilming-Backup-Mac.dmg"
echo ""
echo "Fet: Desfilming-Backup-Mac.dmg"
