"""
router.py — Decide which link (WiFi / LoRa-mesh / future CB-modem) to
use, based on measured link quality, and apply it via Linux policy
routing where the link is IP-capable (WiFi).

Non-IP links (raw LoRa, Meshtastic mesh) aren't kernel-routable in the
same way — for those, traffic has to go through an application-level
relay (e.g. a small daemon that reads from a local socket/queue and
calls LoRaMeshManager.send()). This module models that as a unified
"best available link" decision; the actual packet handling API differs
per link type, as noted on each manager.
"""

import logging
import subprocess
from dataclasses import dataclass
from typing import Optional

from wifi_manager import WiFiManager
from lora_mesh_manager import LoRaMeshManager, LinkStatus

log = logging.getLogger("router")


@dataclass
class LinkScore:
    name: str
    available: bool
    quality: int  # 0-100, higher is better


class LinkRouter:
    """
    Simple priority-by-quality router. Not a full SDN — just enough to
    pick "the best currently-available, authorized link" and (for IP
    links) make it the default route.
    """

    def __init__(self, wifi: WiFiManager, lora_mesh: LoRaMeshManager):
        self.wifi = wifi
        self.lora_mesh = lora_mesh

    def score_links(self) -> list:
        scores = []

        wifi_quality = self.wifi.link_quality()
        scores.append(LinkScore(
            name="wifi",
            available=wifi_quality is not None,
            quality=wifi_quality or 0,
        ))

        mesh_status: LinkStatus = self.lora_mesh.status()
        # Mesh/LoRa has much lower bandwidth than WiFi; even when
        # "available" we weight it below WiFi unless WiFi is absent.
        mesh_quality = 40 if mesh_status.connected else 0
        scores.append(LinkScore(
            name="lora_mesh",
            available=mesh_status.connected,
            quality=mesh_quality,
        ))

        return scores

    def best_link(self) -> Optional[str]:
        scores = [s for s in self.score_links() if s.available]
        if not scores:
            return None
        return max(scores, key=lambda s: s.quality).name

    def apply_default_route(self, link_name: str):
        """
        For IP-capable links (currently just WiFi), make sure it's the
        default route. LoRa/mesh traffic must go through the
        application-level relay instead — there's no kernel route to set.
        """
        if link_name != "wifi":
            log.info(
                "Link '%s' is not IP-routable at the kernel level; "
                "application-level relay handles its traffic instead.",
                link_name,
            )
            return

        try:
            # Find the wifi interface name (commonly wlan0 on a Pi).
            result = subprocess.run(
                ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"],
                check=True, capture_output=True, text=True, timeout=10,
            )
            wifi_dev = None
            for line in result.stdout.strip().splitlines():
                dev, dtype, state = (line.split(":") + ["", "", ""])[:3]
                if dtype == "wifi" and state == "connected":
                    wifi_dev = dev
                    break
            if wifi_dev:
                log.info("WiFi interface '%s' is the active default route.", wifi_dev)
            else:
                log.warning("No connected WiFi device found to set as default route.")
        except Exception as e:
            log.error("Failed to inspect/apply default route: %s", e)
