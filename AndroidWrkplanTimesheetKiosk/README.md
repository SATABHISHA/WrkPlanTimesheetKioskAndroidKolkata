# WrkPlan Timesheet Kiosk

Flutter application for the WrkPlan timesheet kiosk.

## Run on Android

Prerequisites:

- Flutter SDK available on `PATH`
- Python 3.9 or later
- Android SDK with an Android Virtual Device configured, or an Android device
  connected over USB or Android wireless debugging

From the project directory, run:

```sh
python3 scripts/run_flutter.py
```

The runner selects an Android target as follows:

- If both USB/physical and wireless Android devices are connected, it prompts
  you to choose one.
- If only one connected Android device is available, it uses that device
  automatically. If several devices of the same type are connected, it prompts
  you to choose.
- If no physical or wireless device is connected, it uses an already-running
  Android emulator. Otherwise, it starts the first Android emulator listed by
  `flutter emulators`.
- If no Android emulator is configured, it prints instructions to create one
  in Android Studio Device Manager.

The chooser accepts `q` to cancel. Desktop and web targets are ignored. Flutter
run flags can be forwarded, for example:

```sh
python3 scripts/run_flutter.py --release
```

To use a wireless device, pair it first through Android Studio's **Pair Devices
Using Wi-Fi** workflow, then verify it appears in `flutter devices`.

## API reference

See [docs/API_REFERENCE.pdf](docs/API_REFERENCE.pdf) for the service endpoints,
request fields, observed response shapes, and device integration notes.

For an illustrated integration walkthrough with example form requests, JSON
response structures, and end-to-end flows, see
[docs/API_DEVELOPER_GUIDE.pdf](docs/API_DEVELOPER_GUIDE.pdf). Examples are
synthetic and are not captured production responses.
