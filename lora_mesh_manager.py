"""
lora_mesh_manager.py — Manage LoRa point-to-point / LoRaWAN / Meshtastic links.

Important architectural note (unlike WiFi, these protocols have no
"scan and join any visible network" concept):

  * Raw LoRa point-to-point: two or more radios you own, pre-configured
    with the same frequency/spreading factor. There's nothing to
    "discover" — you set matching radio parameters on devices you control.

  * LoRaWAN: joins a specific network server (e.g. The Things Network)
    using OTAA keys (DevEUI/AppEUI/AppKey) that YOU provisioned for your
    device on that server beforehand. This module only ever uses keys
    already present in the vault — it cannot and does not attempt to
    join networks it wasn't given keys for.

  * Meshtastic: an open-source LoRa mesh protocol. Nodes join a "channel"
    using a pre-shared channel key. Again, only keys already in the
    vault are used.

This module assumes a Meshtastic-flashed LoRa node (e.g. Heltec V3,
RAK WisBlock) connected to the Pi over USB serial, using the
`meshtastic` Python library. For raw LoRaWAN-only hardware, swap in a
library appropriate to your LoRaWAN modem (e.g. a serial AT-command
module) — the interface shape below stays the same.
"""

import logging
from dataclasses import dataclass
from typing import Optional

from vault import CredentialVault

log = logging.getLogger("lora_mesh_manager")

try:
    import meshtastic
    import meshtastic.serial_interface
    MESHTASTIC_AVAILABLE = True
except ImportError:
    MESHTASTIC_AVAILABLE = False


@dataclass
class LinkStatus:
    connected: bool
    channel_name: Optional[str] = None
    node_count: Optional[int] = None
    snr: Optional[float] = None


class LoRaMeshManager:
    def __init__(self, vault: CredentialVault, serial_port: Optional[str] = None):
        self.vault = vault
        self.serial_port = serial_port  # e.g. "/dev/ttyUSB0"; None = auto-detect
        self._iface = None

    def connect(self, profile_name: str) -> bool:
        """
        Connect to the LoRa radio over serial and apply a pre-shared
        channel key already stored in the vault under `profile_name`.
        """
        if not MESHTASTIC_AVAILABLE:
            log.error(
                "The 'meshtastic' package isn't installed. "
                "Install with: pip install meshtastic --break-system-packages"
            )
            return False

        channel = self.vault.get_mesh_channel(profile_name)
        if channel is None:
            log.error(
                "No stored credentials for mesh profile '%s'. "
                "Add them first with vault.add_mesh_channel(...).",
                profile_name,
            )
            return False

        try:
            if self.serial_port:
                self._iface = meshtastic.serial_interface.SerialInterface(self.serial_port)
            else:
                self._iface = meshtastic.serial_interface.SerialInterface()
        except Exception as e:
            log.error("Could not open LoRa radio over serial: %s", e)
            return False

        # Applying a channel key/name requires the meshtastic admin API;
        # see meshtastic-python docs for `setChannel` / config export-import.
        # This is intentionally left as an explicit, logged step rather than
        # silently reconfiguring the radio.
        log.info(
            "LoRa radio connected on serial. Channel '%s' configuration "
            "should be applied via `meshtastic --ch-set` or the admin API "
            "using the stored channel key.",
            channel.get("channel_name"),
        )
        return True

    def status(self) -> LinkStatus:
        if self._iface is None:
            return LinkStatus(connected=False)
        try:
            nodes = self._iface.nodes or {}
            return LinkStatus(
                connected=True,
                node_count=len(nodes),
            )
        except Exception as e:
            log.error("Error reading LoRa/mesh status: %s", e)
            return LinkStatus(connected=False)

    def send(self, data: bytes, destination: str = "^all") -> bool:
        """Send a data payload over the mesh/LoRa link."""
        if self._iface is None:
            log.error("LoRa/mesh interface not connected.")
            return False
        try:
            self._iface.sendData(data, destinationId=destination)
            return True
        except Exception as e:
            log.error("Failed to send over LoRa/mesh: %s", e)
            return False

    def close(self):
        if self._iface:
            self._iface.close()
            self._iface = None
