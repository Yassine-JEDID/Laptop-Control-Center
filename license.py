"""
license.py
----------
Hardware fingerprinting + license validation for Control Center.

Machine ID = SHA-256( CPU_ID | MB_Serial | BIOS_Serial )
License hash stored in Google Sheet — one-way, irreversible.
"""

import hashlib
import hmac
import json
import subprocess
from pathlib import Path

_LICENSE_PATH = Path.home() / "Documents" / "ControlCenter" / "license.json"


# ── Secret reconstruction ─────────────────────────────────────────────────────
# Fragments live in separate compiled objects — never adjacent in memory.
# Recombination order and slicing pattern only known from source.

def _secret() -> bytes:
    from dll_bridge import _BV   # fragment 1
    from monitor    import _MV   # fragment 2
    from threads    import _TV   # fragment 3
    from profiles   import _PV   # fragment 4
    # Interleave: take chars at specific strides from each fragment
    raw = _BV[0::2] + _PV[1::2] + _TV[0::3] + _MV[2::3]
    return hashlib.sha512(raw.encode()).digest()


# ── Hardware fingerprint ──────────────────────────────────────────────────────

def _wmic(query: str) -> str:
    try:
        out = subprocess.check_output(
            f"wmic {query}", shell=True,
            stderr=subprocess.DEVNULL, timeout=5
        ).decode("utf-8", errors="ignore")
        lines = [l.strip() for l in out.splitlines() if l.strip()]
        return lines[1] if len(lines) > 1 else ""
    except Exception:
        return ""


def get_machine_id() -> str:
    """Raw hardware fingerprint — show this to the user for registration."""
    cpu_id  = _wmic("cpu get processorid")
    mb_sn   = _wmic("baseboard get serialnumber")
    bios_sn = _wmic("bios get serialnumber")
    raw = f"{cpu_id}|{mb_sn}|{bios_sn}"
    return hashlib.sha256(raw.encode()).hexdigest()


def hash_machine_id(machine_id: str) -> str:
    """
    One-way keyed hash. You call this to generate the value to put in the sheet.
    The app calls this on itself and checks against the sheet.
    """
    return hmac.new(
        _secret(),
        machine_id.encode(),
        hashlib.sha256
    ).hexdigest()


# ── License file ──────────────────────────────────────────────────────────────

def _read_license() -> dict:
    try:
        if _LICENSE_PATH.exists():
            return json.loads(_LICENSE_PATH.read_text())
    except Exception:
        pass
    return {}


def _write_license(data: dict):
    try:
        _LICENSE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _LICENSE_PATH.write_text(json.dumps(data, indent=2))
    except Exception as e:
        print(f"[LICENSE] Write failed: {e}")


# ── Remote check ──────────────────────────────────────────────────────────────

# Google Sheet published as CSV (File → Share → Publish to web → CSV)
# Sheet contains one column: hashed machine IDs, one per row
SHEET_CSV_URL = "YOUR_GOOGLE_SHEET_CSV_URL"


def _fetch_authorized_hashes() -> set:
    try:
        import urllib.request
        req = urllib.request.Request(
            SHEET_CSV_URL,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            text = resp.read().decode("utf-8", errors="ignore")
        return {line.strip() for line in text.splitlines() if len(line.strip()) == 64}
    except Exception as e:
        print(f"[LICENSE] Could not fetch authorized list: {e}")
        return set()


# ── Validation ────────────────────────────────────────────────────────────────

def is_licensed() -> bool:
    """
    1. Check local license.json for cached authorization
    2. Verify stored hash still matches current hardware
    3. Optionally re-check remote sheet
    Returns True if authorized.
    """
    data = _read_license()

    if not data.get("authorized"):
        return False

    # Verify hardware hasn't changed
    current_hash = hash_machine_id(get_machine_id())
    if data.get("hash") != current_hash:
        print("[LICENSE] Hardware mismatch — license invalid")
        return False

    return True


def check_and_activate() -> bool:
    """
    Fetch remote sheet and check if this machine is authorized.
    Caches result locally so offline use works after first check.
    """
    machine_id   = get_machine_id()
    machine_hash = hash_machine_id(machine_id)

    authorized_hashes = _fetch_authorized_hashes()

    if machine_hash in authorized_hashes:
        _write_license({
            "authorized": True,
            "hash": machine_hash,
        })
        print(f"[LICENSE] Authorized.")
        return True
    else:
        print(f"[LICENSE] Not authorized. Machine ID: {machine_id}")
        return False


def get_display_machine_id() -> str:
    """Returns raw machine ID for display to the user during registration."""
    return get_machine_id()
