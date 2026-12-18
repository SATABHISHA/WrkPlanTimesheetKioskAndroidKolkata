#!/usr/bin/env python3
"""Choose an Android target and run this Flutter project on it."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EMULATOR_BOOT_TIMEOUT = 300
EMULATOR_POLL_INTERVAL = 3
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


class RunnerError(Exception):
    """An actionable error while selecting or starting a Flutter target."""


def find_flutter() -> str:
    flutter = shutil.which("flutter")
    if flutter is None:
        raise RunnerError("Flutter was not found on PATH. Install Flutter or add it to PATH.")
    return flutter


def run_flutter_json(flutter: str, args: list[str]) -> Any:
    result = subprocess.run(
        [flutter, *args],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        details = (result.stderr or result.stdout).strip()
        raise RunnerError(
            f"`flutter {' '.join(args)}` failed"
            + (f":\n{details}" if details else ".")
        )
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RunnerError(
            f"`flutter {' '.join(args)}` did not return valid JSON: {error}"
        ) from error


def flutter_devices(flutter: str) -> list[dict[str, Any]]:
    result = run_flutter_json(flutter, ["devices", "--machine"])
    if not isinstance(result, list):
        raise RunnerError("Flutter returned an unexpected device-list format.")
    return [item for item in result if isinstance(item, dict)]


def find_adb() -> str | None:
    adb = shutil.which("adb")
    if adb:
        return adb

    sdk_roots = [
        os.environ.get("ANDROID_SDK_ROOT"),
        os.environ.get("ANDROID_HOME"),
        str(Path.home() / "Library" / "Android" / "sdk"),
        str(Path.home() / "Android" / "Sdk"),
    ]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        sdk_roots.append(str(Path(local_app_data) / "Android" / "Sdk"))

    executable = "adb.exe" if os.name == "nt" else "adb"
    for root in sdk_roots:
        if root:
            candidate = Path(root) / "platform-tools" / executable
            if candidate.is_file():
                return str(candidate)
    return None


def adb_wireless_ids() -> set[str]:
    adb = find_adb()
    if adb is None:
        return set()
    try:
        result = subprocess.run(
            [adb, "devices", "-l"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    if result.returncode != 0:
        return set()

    wireless_ids: set[str] = set()
    for line in result.stdout.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 2 and fields[1] == "device" and is_wireless_serial(fields[0]):
            wireless_ids.add(fields[0].lower())
    return wireless_ids


def is_wireless_serial(serial: str) -> bool:
    normalized = serial.lower()
    return ":" in normalized or "_adb-tls-connect._tcp" in normalized


def is_android(device: dict[str, Any]) -> bool:
    platform = str(device.get("targetPlatform", "")).lower()
    device_id = str(device.get("id", "")).lower()
    return platform.startswith("android") or device_id.startswith("emulator-")


def is_emulator(device: dict[str, Any]) -> bool:
    return bool(device.get("emulator")) or str(device.get("id", "")).lower().startswith(
        "emulator-"
    )


def is_wireless_device(device: dict[str, Any], wireless_ids: set[str]) -> bool:
    device_id = str(device.get("id", ""))
    normalized_id = device_id.lower()
    if normalized_id in wireless_ids or is_wireless_serial(device_id):
        return True

    for key in ("connectionType", "connectionInterface", "transport", "networkType"):
        hint = str(device.get(key, "")).lower()
        if any(marker in hint for marker in ("wireless", "wi-fi", "wifi", "network")):
            return True
    return False


def supported_android_devices(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        device
        for device in devices
        if is_android(device) and device.get("isSupported", True) is not False
    ]


def choose_device(
    devices: list[tuple[dict[str, Any], str]], prompt: bool
) -> dict[str, Any]:
    if len(devices) == 1:
        device, label = devices[0]
        print(f"Using {label} device: {device.get('name', device.get('id'))} "
              f"[{device.get('id')}]")
        return device

    if not prompt:
        device, label = devices[0]
        print(f"Using the first {label} device reported by Flutter: "
              f"{device.get('name', device.get('id'))} [{device.get('id')}]")
        return device

    print("More than one Android device is available. Choose a target:")
    for index, (device, label) in enumerate(devices, start=1):
        print(f"  {index}. {label}: {device.get('name', device.get('id'))} "
              f"[{device.get('id')}]")

    while True:
        try:
            answer = input("Enter a number, or q to cancel: ").strip().lower()
        except EOFError as error:
            raise RunnerError("A device choice is required, but no terminal input is available.") from error
        if answer == "q":
            raise RunnerError("Device selection cancelled.")
        if answer.isdigit() and 1 <= int(answer) <= len(devices):
            return devices[int(answer) - 1][0]
        print(f"Choose a number from 1 to {len(devices)}, or q to cancel.")


def parse_android_emulators(output: str) -> list[dict[str, str]]:
    emulators: list[dict[str, str]] = []
    bullet = "\u2022"
    for line in ANSI_ESCAPE.sub("", output).splitlines():
        if bullet not in line:
            continue
        columns = [column.strip() for column in line.split(bullet)]
        if len(columns) < 4:
            continue
        emulator_id, name, platform = columns[0], columns[1], columns[-1].lower()
        if emulator_id.lower() == "id" or not platform.startswith("android"):
            continue
        emulators.append({"id": emulator_id, "name": name or emulator_id})
    return emulators


def configured_android_emulators(flutter: str) -> list[dict[str, str]]:
    result = subprocess.run(
        [flutter, "emulators"],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        details = (result.stderr or result.stdout).strip()
        raise RunnerError(
            "`flutter emulators` failed"
            + (f":\n{details}" if details else ".")
        )
    return parse_android_emulators(result.stdout + "\n" + result.stderr)


def start_emulator(flutter: str, current_devices: list[dict[str, Any]]) -> dict[str, Any]:
    configured = configured_android_emulators(flutter)
    if not configured:
        raise RunnerError(
            "No Android physical/wireless device is connected and Flutter reported no "
            "configured Android emulator. Create an Android Virtual Device in Android "
            "Studio Device Manager, or connect an Android device, then try again."
        )

    emulator = configured[0]
    print(
        "No physical or wireless Android device is connected. "
        f"Starting the first configured emulator: {emulator['name']} [{emulator['id']}]"
    )
    result = subprocess.run(
        [flutter, "emulators", "--launch", emulator["id"]],
        cwd=PROJECT_ROOT,
        check=False,
    )
    if result.returncode != 0:
        raise RunnerError(
            f"Flutter could not launch emulator {emulator['id']}. "
            "Check Android Studio Device Manager and try again."
        )

    previous_ids = {str(device.get("id", "")) for device in current_devices}
    print("Waiting for the Android emulator to become available...")
    deadline = time.monotonic() + EMULATOR_BOOT_TIMEOUT
    while time.monotonic() < deadline:
        devices = supported_android_devices(flutter_devices(flutter))
        running = [device for device in devices if is_emulator(device)]
        newly_started = [
            device for device in running if str(device.get("id", "")) not in previous_ids
        ]
        if newly_started:
            return choose_device([(newly_started[0], "Android emulator")], prompt=False)
        if running:
            return choose_device([(running[0], "Android emulator")], prompt=False)
        time.sleep(EMULATOR_POLL_INTERVAL)

    raise RunnerError(
        f"Android emulator did not appear in Flutter's device list within "
        f"{EMULATOR_BOOT_TIMEOUT} seconds."
    )


def select_target(flutter: str) -> dict[str, Any]:
    devices = supported_android_devices(flutter_devices(flutter))
    running_emulators = [device for device in devices if is_emulator(device)]
    physical_devices = [device for device in devices if not is_emulator(device)]
    wireless_ids = adb_wireless_ids()
    wireless_devices = [
        device for device in physical_devices if is_wireless_device(device, wireless_ids)
    ]
    usb_devices = [device for device in physical_devices if device not in wireless_devices]

    if usb_devices and wireless_devices:
        options = [(device, "USB / physical") for device in usb_devices]
        options.extend((device, "wireless") for device in wireless_devices)
        return choose_device(options, prompt=True)

    connected_devices = usb_devices or wireless_devices
    if connected_devices:
        options = [
            (device, "wireless" if device in wireless_devices else "USB / physical")
            for device in connected_devices
        ]
        return choose_device(options, prompt=len(options) > 1)

    if running_emulators:
        return choose_device(
            [(device, "running Android emulator") for device in running_emulators],
            prompt=False,
        )
    return start_emulator(flutter, devices)


def main() -> int:
    forwarded_args = sys.argv[1:]
    if forwarded_args in (["-h"], ["--help"]):
        print(
            "Usage: python3 scripts/run_flutter.py [flutter run options]\n"
            "Selects an Android device or starts an Android emulator, then runs Flutter.\n"
            "Device flags (-d / --device-id) are managed by this script."
        )
        return 0
    if any(
        arg in ("-d", "--device-id") or arg.startswith("--device-id=")
        for arg in forwarded_args
    ):
        print("This script chooses the device; do not pass -d or --device-id.", file=sys.stderr)
        return 2
    if not (PROJECT_ROOT / "pubspec.yaml").is_file():
        print(f"Flutter project file not found under {PROJECT_ROOT}.", file=sys.stderr)
        return 2

    try:
        flutter = find_flutter()
        device = select_target(flutter)
        device_id = str(device["id"])
        command = [flutter, "run", "-d", device_id, *forwarded_args]
        print(f"Running Flutter on {device.get('name', device_id)} [{device_id}]...")
        return subprocess.call(command, cwd=PROJECT_ROOT)
    except RunnerError as error:
        print(f"run_flutter: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nrun_flutter: cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
