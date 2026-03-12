cd /d "%~dp0"

pip install PyInstaller

python -m PyInstaller --noconsole --onedir --icon=rgboff.ico --name="Gigabyte Control Center" --add-data="InsydeDCHU.dll;." control_center.py