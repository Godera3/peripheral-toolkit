import sys
import os
import subprocess
import json
import logging

# Ensure we can import the core module from the parent directory
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from headset import core

logger = logging.getLogger("barracuda-backend")

def get_battery() -> int:
    """Get battery percentage. Returns -1 if headset off/disconnected."""
    try:
        return core.get_battery()
    except Exception as e:
        logger.debug(f"get_battery failed: {e}")
        return -1

def get_battery_detailed() -> dict:
    """Get detailed battery info: level, charging, connected."""
    try:
        return core.get_battery_detailed()
    except Exception as e:
        logger.debug(f"get_battery_detailed failed: {e}")
        return {"level": -1, "charging": False, "connected": False}

def set_eq_mode(mode: str):
    """mode: 'game', 'music', 'movie', 'custom'"""
    try:
        core.set_eq(mode)
    except Exception as e:
        logger.error(f"Error setting EQ: {e}")

def get_eq() -> str:
    """Get current EQ mode as string."""
    try:
        return core.get_eq()
    except Exception as e:
        logger.debug(f"get_eq failed: {e}")
        return "game"

def set_sidetone_volume(percent: int):
    try:
        core.set_sidetone_volume(percent)
    except Exception as e:
        logger.error(f"Error setting sidetone volume: {e}")

def get_sidetone_volume() -> int:
    """Get sidetone volume as percentage 0-100."""
    try:
        val = core.get_sidetone_volume()
        if val >= 0:
            return round((val / 15.0) * 100)
        return 0
    except Exception as e:
        logger.debug(f"get_sidetone_volume failed: {e}")
        return 0

def set_sidetone_manual(on: bool):
    try:
        core.set_sidetone(on)
    except Exception as e:
        logger.error(f"Error toggling sidetone: {e}")

def toggle_smart_sidetone(on: bool):
    """Starts or stops the systemd background daemon."""
    action = "start" if on else "stop"
    try:
        subprocess.run(["systemctl", "--user", action, "barracuda-sidetone.service"], check=True, timeout=5)
    except subprocess.TimeoutExpired:
        logger.error("systemctl timed out")
    except Exception as e:
        logger.error(f"Failed to toggle smart sidetone daemon: {e}")

def get_smart_sidetone_status() -> bool:
    """Checks if the systemd background daemon is currently running."""
    try:
        res = subprocess.run(["systemctl", "--user", "is-active", "barracuda-sidetone.service"], capture_output=True, text=True, timeout=3)
        return res.stdout.strip() == "active"
    except Exception:
        return False

def set_lights(on: bool):
    try:
        if on:
            core.set_lights_on()
        else:
            core.set_lights_off()
    except Exception as e:
        logger.error(f"Error toggling lights: {e}")

def get_lights_state() -> bool:
    try:
        return core.get_lights_state()
    except Exception as e:
        logger.debug(f"get_lights_state failed: {e}")
        return False

def set_color(hex_color: str):
    try:
        r = int(hex_color[1:3], 16)
        g = int(hex_color[3:5], 16)
        b = int(hex_color[5:7], 16)
        core.set_color(r, g, b)
    except Exception as e:
        logger.error(f"Error setting color: {e}")

def get_link_state() -> int:
    try:
        return core.get_link_state()
    except Exception as e:
        logger.debug(f"get_link_state failed: {e}")
        return 1

def get_firmware_version() -> str:
    """Get firmware version string."""
    try:
        return core.get_firmware_version()
    except Exception as e:
        logger.debug(f"get_firmware_version failed: {e}")
        return "Unknown"

def is_bluetooth_connected() -> bool:
    """Checks if the headset is connected via PipeWire/Bluetooth."""
    try:
        res = subprocess.run(["pactl", "list", "sinks", "short"], capture_output=True, text=True, timeout=3)
        return "bluez_output" in res.stdout.lower()
    except Exception as e:
        logger.debug(f"is_bluetooth_connected failed: {e}")
        return False

def set_default_sink(device_type: str):
    """Automatically switches audio between the 2.4GHz dongle and Bluetooth."""
    try:
        if device_type == "bluetooth":
            # 1. First, force the Bluetooth card to the high-quality A2DP profile
            cards = subprocess.run(["pactl", "list", "cards", "short"], capture_output=True, text=True, timeout=3).stdout
            for card in cards.splitlines():
                if "bluez" in card:
                    card_id = card.split()[0]
                    subprocess.run(["pactl", "set-card-profile", card_id, "a2dp-sink"], timeout=3)
                    break
            
        # 2. Find the correct sink
        res = subprocess.run(["pactl", "list", "sinks", "short"], capture_output=True, text=True, timeout=3)
        sinks = res.stdout.splitlines()
        
        target_sink = None
        for sink in sinks:
            if device_type == "bluetooth" and "bluez_output" in sink:
                target_sink = sink.split()[1]
                break
            elif device_type == "wireless" and "alsa_output.usb-MediaTek_Inc_Razer" in sink:
                target_sink = sink.split()[1]
                break
                
        if target_sink:
            # Set as default
            subprocess.run(["pactl", "set-default-sink", target_sink], timeout=3)
            # Move all currently playing streams
            streams = subprocess.run(["pactl", "list", "short", "sink-inputs"], capture_output=True, text=True, timeout=3)
            for stream in streams.stdout.splitlines():
                stream_id = stream.split()[0]
                subprocess.run(["pactl", "move-sink-input", stream_id, target_sink], timeout=3)
            logger.info(f"Audio automatically routed to: {target_sink}")
        else:
            logger.warning(f"Could not find sink for {device_type}")
    except subprocess.TimeoutExpired:
        logger.error("pactl command timed out")
    except Exception as e:
        logger.error(f"Failed to switch audio sink: {e}")