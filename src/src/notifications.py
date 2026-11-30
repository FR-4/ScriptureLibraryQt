#Author: FR-4 <frivera4@byu.edu>
#License: GPL-3.0
"""
Desktop notification helper for Scripture Library Qt.
Uses freedesktop D-Bus interface (org.freedesktop.Notifications)
with fallback to the 'notify-send' CLI.
"""

import logging
import os
import shutil
import subprocess

logger = logging.getLogger(__name__)

def send_notification(summary: str, body: str, icon_name: str = "scripturelibrary", timeout_ms: int = 5000) -> bool:
    """
    Sends a desktop notification using PySide6.QtDBus if available,
    falling back to notify-send CLI.
    """
    # 1. Try PySide6.QtDBus
    try:
        from PySide6.QtDBus import QDBusInterface, QDBusConnection
        bus = QDBusConnection.sessionBus()
        if bus.isConnected():
            notify_iface = QDBusInterface(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                bus
            )
            if notify_iface.isValid():
                # Method signature for Notify:
                # (app_name: s, replaces_id: u, app_icon: s, summary: s, body: s,
                #  actions: as, hints: a{sv}, expire_timeout: i) -> u
                reply = notify_iface.call(
                    "Notify",
                    "Scripture Library",
                    0,
                    icon_name,
                    summary,
                    body,
                    [],
                    {},
                    timeout_ms
                )
                if not reply.isError():
                    return True
    except Exception as e:
        logger.debug(f"QtDBus notification failed: {e}")

    # 2. Fallback to notify-send CLI
    if shutil.which("notify-send"):
        try:
            cmd = ["notify-send", "-a", "Scripture Library", "-i", icon_name, summary, body]
            subprocess.run(cmd, check=False)
            return True
        except Exception as e:
            logger.debug(f"notify-send CLI failed: {e}")

    return False
