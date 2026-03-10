cd /d "%~dp0"

python -m nuitka --standalone --output-filename="Gigabyte Control Center" --windows-icon-from-ico=rgboff.ico --windows-console-mode=disable --enable-plugin=tk-inter --enable-plugin=tk-inter control_center.py