"""
vault.py — Encrypted local credential store.

This module stores ONLY credentials the user explicitly adds (WiFi PSKs,
LoRaWAN AppKeys, mesh channel keys). It never scans for, guesses, or
attempts to crack credentials for networks the user hasn't authorized.

The vault is encrypted at rest using a key stored in the OS keyring
(falls back to a local key file with 0600 permissions if no keyring
backend is available — fine for a headless Pi, but note this is less
secure than a hardware-backed keyring).
"""

import json
import os
import stat
from pathlib import Path
from cryptography.fernet import Fernet

VAULT_DIR = Path.home() / ".config" / "netgateway"
VAULT_FILE = VAULT_DIR / "vault.enc"
KEY_FILE = VAULT_DIR / "vault.key"


def _get_or_create_key() -> bytes:
    """Load the vault encryption key, generating one on first run."""
    VAULT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        import keyring
        existing = keyring.get_password("netgateway", "vault_key")
        if existing:
            return existing.encode()
        new_key = Fernet.generate_key()
        keyring.set_password("netgateway", "vault_key", new_key.decode())
        return new_key
    except Exception:
        # Fallback: local key file, locked down to the owner only.
        if KEY_FILE.exists():
            return KEY_FILE.read_bytes()
        new_key = Fernet.generate_key()
        KEY_FILE.write_bytes(new_key)
        os.chmod(KEY_FILE, stat.S_IRUSR | stat.S_IWUSR)
        return new_key


class CredentialVault:
    """
    Simple encrypted key-value store, organized by network type.

    Structure:
    {
        "wifi":  {"<SSID>": {"psk": "..."}},
        "lorawan": {"<name>": {"dev_eui": "...", "app_eui": "...", "app_key": "..."}},
        "mesh":  {"<name>": {"channel_key": "...", "channel_name": "..."}}
    }
    """

    def __init__(self):
        self._fernet = Fernet(_get_or_create_key())
        self._data = self._load()

    def _load(self) -> dict:
        if not VAULT_FILE.exists():
            return {"wifi": {}, "lorawan": {}, "mesh": {}}
        encrypted = VAULT_FILE.read_bytes()
        decrypted = self._fernet.decrypt(encrypted)
        return json.loads(decrypted.decode())

    def _save(self):
        raw = json.dumps(self._data).encode()
        encrypted = self._fernet.encrypt(raw)
        VAULT_FILE.write_bytes(encrypted)
        os.chmod(VAULT_FILE, stat.S_IRUSR | stat.S_IWUSR)

    # --- WiFi ---
    def add_wifi(self, ssid: str, psk: str):
        """Register a WiFi network you are authorized to join."""
        self._data["wifi"][ssid] = {"psk": psk}
        self._save()

    def remove_wifi(self, ssid: str):
        self._data["wifi"].pop(ssid, None)
        self._save()

    def known_wifi_ssids(self) -> list:
        return list(self._data["wifi"].keys())

    def get_wifi_psk(self, ssid: str):
        entry = self._data["wifi"].get(ssid)
        return entry["psk"] if entry else None

    # --- LoRaWAN ---
    def add_lorawan(self, name: str, dev_eui: str, app_eui: str, app_key: str):
        """
        Register join keys for a LoRaWAN device/network you already
        provisioned on a network server (e.g. The Things Network).
        This does NOT discover or brute-force keys.
        """
        self._data["lorawan"][name] = {
            "dev_eui": dev_eui,
            "app_eui": app_eui,
            "app_key": app_key,
        }
        self._save()

    def get_lorawan(self, name: str):
        return self._data["lorawan"].get(name)

    def known_lorawan(self) -> list:
        return list(self._data["lorawan"].keys())

    # --- Mesh ---
    def add_mesh_channel(self, name: str, channel_key: str, channel_name: str = "Primary"):
        """Register a pre-shared channel key for a mesh network (e.g. Meshtastic)."""
        self._data["mesh"][name] = {
            "channel_key": channel_key,
            "channel_name": channel_name,
        }
        self._save()

    def get_mesh_channel(self, name: str):
        return self._data["mesh"].get(name)

    def known_mesh(self) -> list:
        return list(self._data["mesh"].keys())
