"""Single bounded screen-reading exercise on a disposable CI emulator."""
import os
import re
import subprocess
from xml.etree import ElementTree

from emulator_smoke import wait_for_boot, screenshot_with_retry, ui_hierarchy_with_retry
from phone_use.adb import ADBDevice
from phone_use.llm import OpenAICompatibleClient


def display_bounds(device):
    root = ElementTree.fromstring(ui_hierarchy_with_retry(device))
    rows = [n for n in root.iter("node") if n.get("text") == "Display"
            and n.get("package") == "com.android.settings"]
    if len(rows) != 1:
        raise RuntimeError("Expected exactly one Settings Display row")
    x1, y1, x2, y2 = map(int, re.findall(r"-?\d+", rows[0].get("bounds")))
    return (x1 + x2) // 2, (y1 + y2) // 2


def main():
    if os.getenv("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Disposable CI emulator required")
    wait_for_boot()
    devices = ADBDevice.list_devices()
    if len(devices) != 1 or not re.fullmatch(r"emulator-\d+", devices[0].serial):
        raise RuntimeError("Expected one emulator")
    device = ADBDevice(devices[0].serial)
    subprocess.run(["adb", "-s", device.serial, "shell", "am", "start", "-W",
                    "-a", "android.settings.SETTINGS"], check=True)
    target = display_bounds(device)
    client = OpenAICompatibleClient(base_url="http://127.0.0.1:11434/v1",
                                    model="qwen2.5vl:3b", timeout=300)
    label = client.step(
        system="Read the screenshot. Return only the exact visible row title for changing screen brightness. No explanation.",
        history=[], screenshot_png=screenshot_with_retry(device), screen_text="",
    ).strip().strip('*."').lower()
    if label != "display" or display_bounds(device) != target:
        raise RuntimeError("Visual decision or live accessibility target did not match")
    print("Vision selected Display using screenshot only")
    device.tap(*target)
    root = ElementTree.fromstring(ui_hierarchy_with_retry(device))
    if not any(n.get("package") == "com.android.settings" and
               "brightness" in n.get("text", "").lower() for n in root.iter("node")):
        raise RuntimeError("Brightness control not visible after navigation")
    print("Verified brightness control. No setting changed.")
    device.key("BACK")


if __name__ == "__main__":
    main()
