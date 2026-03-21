"""
updater.py
----------
Auto-update system for KeyLight.

Drive folder (public) contains:
  - version.txt                      → plain integer e.g. "2"
  - GigabyteControlCenter_setup.exe  → latest installer

File IDs in Google Drive NEVER change — even if you rename or replace
the file content. Only deleting and re-uploading creates a new ID.
To update: right-click file in Drive → "Manage versions" → upload new version.

To get a file ID: right-click → Share → Copy link
  https://drive.google.com/file/d/THIS_IS_THE_ID/view
  https://drive.google.com/file/d/16QQaARDZ23LxL8a6VFBnWyuQ9ge0V8qH/view?usp=sharing
  https://drive.google.com/file/d/187PQpM1zk9mEWzYC8XH06qGKGQ3CbSok/view?usp=sharing
"""

import json
import sys
import subprocess
import tempfile
import threading
from pathlib import Path
from datetime import datetime, timezone

# ── Config — paste your file IDs here ────────────────────────────────────────

VERSION_FILE_ID   = "187PQpM1zk9mEWzYC8XH06qGKGQ3CbSok"
INSTALLER_FILE_ID = "16QQaARDZ23LxL8a6VFBnWyuQ9ge0V8qH"

# How many hours between automatic checks
CHECK_INTERVAL_HOURS = 6
 
_SETTINGS = Path.home() / "Documents" / "GigabyteControlCenter" / "settings.json"
 
# ── Settings helpers ──────────────────────────────────────────────────────────
 
def _read_settings() -> dict:
    try:
        if _SETTINGS.exists():
            return json.loads(_SETTINGS.read_text())
    except Exception:
        pass
    return {}
 
 
def _write_settings(data: dict):
    try:
        _SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        _SETTINGS.write_text(json.dumps(data, indent=2))
    except Exception as e:
        print(f"[UPDATE] Failed to write settings: {e}")
 
 
def get_local_version() -> int:
    try:
        return int(_read_settings().get("version", 0))
    except Exception:
        return 0
 
 
def save_local_version(version: int):
    data = _read_settings()
    data["version"] = version
    _write_settings(data)
 
 
def get_last_check() -> datetime | None:
    try:
        raw = _read_settings().get("last_update_check")
        if raw:
            return datetime.fromisoformat(raw)
    except Exception:
        pass
    return None
 
 
def save_last_check():
    data = _read_settings()
    data["last_update_check"] = datetime.now(timezone.utc).isoformat()
    _write_settings(data)
 
 
def is_check_due() -> bool:
    last = get_last_check()
    if last is None:
        return True
    delta = datetime.now(timezone.utc) - last
    return delta.total_seconds() >= CHECK_INTERVAL_HOURS * 3600
 
# ── Drive helpers ─────────────────────────────────────────────────────────────
 
def _drive_fetch_text(file_id: str) -> str:
    import urllib.request
    url = f"https://drive.google.com/uc?export=download&id={file_id}&confirm=1"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        content = resp.read().decode("utf-8", errors="ignore").strip()
    if content.lstrip().startswith("<"):
        raise ValueError("Got HTML — make sure the file is shared publicly")
    return content
 
 
def _drive_download(file_id: str, dest: str):
    import urllib.request
    url = f"https://drive.google.com/uc?export=download&id={file_id}&confirm=1"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        with open(dest, "wb") as f:
            f.write(resp.read())
 
# ── Core ──────────────────────────────────────────────────────────────────────
 
def check_for_updates(on_update_available=None, force=False):
    """
    Check for updates in a background thread.
    Skips if checked less than CHECK_INTERVAL_HOURS ago, unless force=True.
    """
    def _check():
        import traceback
        try:
            if not force and not is_check_due():
                last = get_last_check()
                print(f"[UPDATE] Skipping — last checked {last.strftime('%Y-%m-%d %H:%M')} UTC")
                return
 
            print(f"[UPDATE] Checking for updates (force={force})...")
            local  = get_local_version()
            print(f"[UPDATE] Local version: {local}")
 
            remote_str = _drive_fetch_text(VERSION_FILE_ID)
            print(f"[UPDATE] Remote version string: {repr(remote_str)}")
            remote = int(remote_str)
 
            save_last_check()
            print(f"[UPDATE] Local v{local}  Remote v{remote}")
 
            if remote <= local:
                print("[UPDATE] Already up to date.")
                return
 
            print(f"[UPDATE] Update available: v{local} → v{remote}")
            if on_update_available:
                on_update_available(remote)
            else:
                _do_update(remote)
 
        except Exception as e:
            print(f"[UPDATE] Check failed: {e}")
            traceback.print_exc()
 
    t = threading.Thread(target=_check, daemon=True)
    t.start()
    print(f"[UPDATE] Background check thread started (id={t.ident})")
 
 
def _do_update(new_version: int):
    try:
        tmp = tempfile.NamedTemporaryFile(
            suffix=".exe", delete=False, prefix="ControlCenter_update_")
        tmp.close()
        print("[UPDATE] Downloading installer...")
        _drive_download(INSTALLER_FILE_ID, tmp.name)
        print("[UPDATE] Launching installer...")
        save_local_version(new_version)
        subprocess.Popen([tmp.name, "/S", "/NORESTART"],
                         creationflags=subprocess.CREATE_NO_WINDOW)
        sys.exit(0)
    except Exception as e:
        print(f"[UPDATE] Failed: {e}")
 
 
def prompt_and_update(root, new_version: int):
    from tkinter import messagebox
    def _ask():
        if messagebox.askyesno("Update Available",
                f"Version {new_version} is available.\n\n"
                "Install now? The app will restart automatically.",
                icon="info"):
            threading.Thread(target=_do_update, args=(new_version,), daemon=True).start()
    root.after(0, _ask)
 