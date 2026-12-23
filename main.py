"""
main.py — Unified network gateway daemon for Raspberry Pi.

Periodically:
  1. Scans WiFi and connects to any known/authorized network in range.
  2. Checks LoRa/mesh link status.
  3. Picks the best available link and (for WiFi) applies it as default route.

This does NOT:
  - Attempt to join WiFi networks without a stored, user-provided password.
  - Guess, brute-force, or bypass authentication on any network.
  - Discover or join LoRaWAN/mesh networks without pre-provisioned keys.

Run with: python3 main.py
Stop with Ctrl+C.
"""

import logging
import time

from vault import CredentialVault
from wifi_manager import WiFiManager
from lora_mesh_manager import LoRaMeshManager
from router import LinkRouter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
log = logging.getLogger("gateway")

POLL_INTERVAL_SECONDS = 30


def main():
    vault = CredentialVault()

    # --- One-time example setup (comment out after first run / move to a CLI) ---
    # vault.add_wifi("MyHomeNetwork", "correct-horse-battery-staple")
    # vault.add_mesh_channel("my_mesh", channel_key="<base64-psk>", channel_name="Primary")
    # vault.add_lorawan("my_node", dev_eui="...", app_eui="...", app_key="...")

    wifi = WiFiManager(vault, allow_open_networks=False)
    lora_mesh = LoRaMeshManager(vault)
    router = LinkRouter(wifi, lora_mesh)

    # Try bringing up the mesh/LoRa link once at startup, if configured.
    known_mesh = vault.known_mesh()
    if known_mesh:
        lora_mesh.connect(known_mesh[0])

    log.info("Gateway daemon starting. Known WiFi SSIDs: %s", vault.known_wifi_ssids())

    try:
        while True:
            connected_ssid = wifi.auto_connect()
            if connected_ssid:
                log.info("WiFi active on: %s", connected_ssid)
            else:
                log.info("No authorized WiFi network in range right now.")

            best = router.best_link()
            if best:
                log.info("Best available link: %s", best)
                router.apply_default_route(best)
            else:
                log.warning("No links available at all (WiFi or LoRa/mesh).")

            time.sleep(POLL_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        log.info("Shutting down.")
        lora_mesh.close()


if __name__ == "__main__":
    main()
