"""Single bounded screen-reading exercise on a disposable CI emulator."""
from io import BytesIO
import os
import re
import subprocess
import time
from xml.etree import ElementTree

from PIL import Image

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
    # Settings loads suggestions asynchronously on a fresh boot.
    time.sleep(25)
    target = display_bounds(device)
    for _ in range(3):
        time.sleep(2)
        current = display_bounds(device)
        if current == target:
            break
        target = current
    else:
        raise RuntimeError("Settings layout did not settle")
    client = OpenAICompatibleClient(base_url="http://127.0.0.1:11434/v1",
                                    model="qwen2.5vl:3b", timeout=300)
    # Bound vision token cost on a CPU runner. Keep the entire screen visible.
    image = Image.open(BytesIO(screenshot_with_retry(device)))
    image.thumbnail((480, 1024))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    label = client.step(
        system="You are navigating Android Settings. Which visible top-level category would you tap to change screen brightness? Output just the category title in English, without explanation or punctuation.",
        history=[], screenshot_png=buffer.getvalue(), screen_text="Choose the category for screen brightness from this screenshot.",
    ).strip().strip('*."').lower()
    print("Visual response:", ascii(label[:64]))
    if label != "display":
        raise RuntimeError("Unexpected visual decision")
    if display_bounds(device) != target:
        raise RuntimeError("Screen changed during inference")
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
