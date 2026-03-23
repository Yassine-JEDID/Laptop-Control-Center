cd /d "%~dp0"

::pip install PyInstaller
:: python -m PyInstaller --noconsole --onedir --icon=rgboff.ico --name="Control Center" --add-data="InsydeDCHU.dll;." control_center.py


pip install Nuitka

python -m nuitka --standalone --onefile --windows-console-mode=disable --windows-icon-from-ico=rgboff.ico --output-filename=ControlCenter.exe --output-dir=dist --assume-yes-for-downloads --include-data-files=InsydeDCHU.dll=InsydeDCHU.dll --include-data-files=rgboff.ico=rgboff.ico --include-package=tkinter --include-package=PIL --include-package=pystray --include-package=pynput --include-package=mss --include-package=numpy --include-package=psutil --include-package=pynvml --nofollow-import-to=pystray._darwin --nofollow-import-to=pystray._appindicator --nofollow-import-to=pystray._gtk --nofollow-import-to=pystray._xorg --nofollow-import-to=pynput.keyboard._darwin --nofollow-import-to=pynput.keyboard._xorg --nofollow-import-to=pynput.keyboard._uinput --nofollow-import-to=pynput.mouse._darwin --nofollow-import-to=pynput.mouse._xorg --nofollow-import-to=pynput._util.darwin --nofollow-import-to=pynput._util.xorg --nofollow-import-to=pynput._util.uinput --enable-plugin=tk-inter --python-flag=no_docstrings --python-flag=no_asserts control_center.py
