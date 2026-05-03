"""
updater.py
----------
Auto-update system for KeyLight.

Drive folder (public) contains:
  - version.txt                      → plain float e.g. "1.2"
  - ControlCenter_setup.exe  → latest installer
"""

import json
import threading
import webbrowser
from pathlib import Path
from datetime import datetime, timezone

# ── Config — paste your file IDs here ────────────────────────────────────────

VERSION_FILE_ID   = "187PQpM1zk9mEWzYC8XH06qGKGQ3CbSok"
INSTALLER_FILE_ID = "16QQaARDZ23LxL8a6VFBnWyuQ9ge0V8qH"

# How many hours between automatic checks
CHECK_INTERVAL_HOURS = 6

_SETTINGS = Path.home() / "Documents" / "ControlCenter" / "settings.json"

# ── LOCAL VERSION (HARDCODED) ────────────────────────────────────────────────

LOCAL_VERSION: float = 1.2

# ── Settings helpers (only for last check) ───────────────────────────────────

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


def _installer_browser_url() -> str:
    return (
        f"https://drive.google.com/uc"
        f"?export=download&id={INSTALLER_FILE_ID}&confirm=1"
    )

# ── Core ─────────────────────────────────────────────────────────────────────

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
            local = LOCAL_VERSION
            print(f"[UPDATE] Local version: {local}")

            remote_str = _drive_fetch_text(VERSION_FILE_ID)
            print(f"[UPDATE] Remote version string: {repr(remote_str)}")
            remote = float(remote_str)

            save_last_check()
            print(f"[UPDATE] Local v{local}  Remote v{remote}")

            if remote <= local:
                print("[UPDATE] Already up to date.")
                return

            print(f"[UPDATE] Update available: v{local} → v{remote}")
            if on_update_available:
                on_update_available(remote)
            else:
                _open_download_in_browser(remote)

        except Exception as e:
            print(f"[UPDATE] Check failed: {e}")
            traceback.print_exc()

    t = threading.Thread(target=_check, daemon=True)
    t.start()
    print(f"[UPDATE] Background check thread started (id={t.ident})")


def _open_download_in_browser(new_version: float):
    """
    Opens the installer download in the user's browser.
    """
    url = _installer_browser_url()
    print(f"[UPDATE] Opening download in browser: {url}")
    webbrowser.open(url)


def prompt_and_update(root, new_version: float):
    from tkinter import messagebox

    def _ask():
        if messagebox.askyesno(
            "Update Available",
            f"Version {new_version} is available.\n\n"
            "Open download page in your browser?",
            icon="info",
        ):
            threading.Thread(
                target=_open_download_in_browser,
                args=(new_version,),
                daemon=True,
            ).start()

    root.after(0, _ask)
