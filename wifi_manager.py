"""
wifi_manager.py — Scan for visible WiFi access points and connect
automatically ONLY when:
  (a) the SSID has a credential already stored in the vault by the user, or
  (b) the network is open AND the caller has explicitly allowed
      auto-joining open networks (off by default).

This module never attempts passwords it wasn't given, never brute-forces,
and never tries to bypass authentication.

Requires NetworkManager (nmcli) on the Raspberry Pi — this is the default
on Raspberry Pi OS.
"""

import subprocess
import logging
from dataclasses import dataclass
from typing import List, Optional

from vault import CredentialVault

log = logging.getLogger("wifi_manager")


@dataclass
class AccessPoint:
    ssid: str
    signal: int        # 0-100
    security: str       # e.g. "WPA2", "--" for open
    in_use: bool


class WiFiManager:
    def __init__(self, vault: CredentialVault, allow_open_networks: bool = False):
        self.vault = vault
        self.allow_open_networks = allow_open_networks

    def scan(self) -> List[AccessPoint]:
        """Return currently visible access points."""
        try:
            subprocess.run(
                ["nmcli", "device", "wifi", "rescan"],
                check=False, capture_output=True, timeout=15,
            )
            result = subprocess.run(
                ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,IN-USE", "device", "wifi", "list"],
                check=True, capture_output=True, text=True, timeout=15,
            )
        except subprocess.CalledProcessError as e:
            log.error("WiFi scan failed: %s", e.stderr)
            return []
        except FileNotFoundError:
            log.error("nmcli not found — is NetworkManager installed?")
            return []

        aps = []
        for line in result.stdout.strip().splitlines():
            # nmcli -t uses ':' as separator; SSIDs can contain '\:' escaped
            parts = line.split(":")
            if len(parts) < 4:
                continue
            ssid, signal, security, in_use = parts[0], parts[1], parts[2], parts[3]
            if not ssid:
                continue
            aps.append(AccessPoint(
                ssid=ssid,
                signal=int(signal) if signal.isdigit() else 0,
                security=security or "--",
                in_use=(in_use.strip() == "*"),
            ))
        return aps

    def best_known_ap(self, aps: Optional[List[AccessPoint]] = None) -> Optional[AccessPoint]:
        """Pick the strongest-signal AP we're authorized to join."""
        aps = aps if aps is not None else self.scan()
        known_ssids = set(self.vault.known_wifi_ssids())

        candidates = []
        for ap in aps:
            if ap.ssid in known_ssids:
                candidates.append(ap)
            elif ap.security in ("", "--") and self.allow_open_networks:
                candidates.append(ap)

        if not candidates:
            return None
        return max(candidates, key=lambda a: a.signal)

    def connect(self, ssid: str) -> bool:
        """Connect to a specific SSID using a stored credential (if any)."""
        psk = self.vault.get_wifi_psk(ssid)

        cmd = ["nmcli", "device", "wifi", "connect", ssid]
        if psk:
            cmd += ["password", psk]

        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            log.error("nmcli not found — is NetworkManager installed?")
            return False

        if result.returncode == 0:
            log.info("Connected to %s", ssid)
            return True
        log.error("Failed to connect to %s: %s", ssid, result.stderr.strip())
        return False

    def auto_connect(self) -> Optional[str]:
        """
        Scan, pick the best authorized AP, and connect to it.
        Returns the SSID connected to, or None if nothing suitable was found.
        """
        ap = self.best_known_ap()
        if ap is None:
            log.info("No authorized/known WiFi networks currently in range.")
            return None
        if ap.in_use:
            return ap.ssid  # already connected
        if self.connect(ap.ssid):
            return ap.ssid
        return None

    def link_quality(self) -> Optional[int]:
        """Return 0-100 signal strength of the currently active WiFi link, if any."""
        for ap in self.scan():
            if ap.in_use:
                return ap.signal
        return None
