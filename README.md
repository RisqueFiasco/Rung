[README.md](https://github.com/user-attachments/files/36736811/README.md)
# Unified Network Gateway (Raspberry Pi)

A modular daemon that manages multiple radio links — WiFi, LoRa/Meshtastic
mesh, and (future) CB-with-modem — from one place, auto-connecting to
networks you're authorized to use and routing traffic over the best
available link.

## What this does

- **WiFi**: scans visible access points, connects automatically to any
  SSID with a password you've already stored in the vault. Can optionally
  auto-join open networks (off by default).
- **LoRa / Meshtastic mesh**: connects to a LoRa radio over USB serial and
  applies a pre-shared channel key you've already stored. No scanning for
  "available" mesh networks — LoRa/mesh doesn't work that way; you
  provision keys on your own nodes ahead of time (same for LoRaWAN
  OTAA keys, if you're using a network-server setup like The Things
  Network instead of raw point-to-point).
- **Credential vault**: a local, encrypted store for WiFi PSKs, LoRaWAN
  keys, and mesh channel keys. Encryption key is kept in the OS keyring
  when available, else a locked-down local file.
- **Router**: scores available links by quality and picks the best one;
  applies it as the default IP route for WiFi. Non-IP links (raw LoRa,
  mesh) need an application-level relay instead of a kernel route — see
  `lora_mesh_manager.py` for the send/receive API to build that relay on.

## What this deliberately does NOT do

- It never attempts a WiFi network without a password you've entered.
- It never attempts to guess, crack, or bypass authentication of any kind.
- It never "discovers and joins" LoRaWAN or mesh networks — those require
  pre-provisioned keys from a network server or pre-shared mesh channel
  you set up yourself.
- CB radio is not included as a data link here: standard CB is analog
  voice with no inherent data/auth layer. If you want CB to carry data,
  you'd pair it with a separate packet modem (e.g. an AFSK/APRS-style
  TNC) — once you tell me which modem/hardware, I can add a manager
  module for it following the same pattern as the others.

## Setup

```bash
# On the Raspberry Pi (Raspberry Pi OS, NetworkManager installed by default)
pip install -r requirements.txt --break-system-packages

# First run: add credentials for networks you're authorized to use.
python3 -c "
from vault import CredentialVault
v = CredentialVault()
v.add_wifi('YourSSID', 'your-password')
v.add_mesh_channel('home_mesh', channel_key='base64-psk-from-your-node', channel_name='Primary')
"

# Run the daemon
python3 main.py
```

## Extending it

Each manager (`wifi_manager.py`, `lora_mesh_manager.py`) exposes the same
shape: a way to list/check what's authorized, a `connect()`, and a status
check. Add a new file following that pattern for another link type (CB
packet modem, Zigbee, Bluetooth mesh, etc.) and register it in
`router.py`'s `score_links()`.
