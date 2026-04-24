cd /d "%~dp0"

::pip install PyInstaller
:: python -m PyInstaller --noconsole --onedir --icon=rgboff.ico --name="Control Center" --add-data="InsydeDCHU.dll;." control_center.py


pip install Nuitka

python -m nuitka --standalone --onefile --windows-console-mode=disable --windows-icon-from-ico=rgboff.ico --output-filename=ControlCenter.exe --output-dir=dist --assume-yes-for-downloads --include-data-files=InsydeDCHU.dll=InsydeDCHU.dll --include-data-files=rgboff.ico=rgboff.ico --python-flag=no_docstrings --python-flag=no_asserts --enable-plugin=tk-inter --include-module=win32serviceutil --include-module=win32service --include-module=win32event --include-module=servicemanager control_center.py
