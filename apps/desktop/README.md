# MI50 Active Cooling desktop companion

This is the first native desktop shell for the MI50 Active Cooling Project. It reuses the repository's existing static frontend from `site/` and adds a Tauri 2 / Rust backend.

**Current scope:** desktop-only USB serial discovery, connection, read-only byte capture, and timestamped JSONL logging.

**Not implemented:** fan commands, firmware updates, RPM/phase control, GPU sensor adapters, Python/OpenFOAM job execution, frequency-resolved acoustics, or mobile USB support. No packaged installers are published yet.

## Why serial capture is read-only

The fan-hub USB protocol has not been frozen or validated against hardware. The desktop shell therefore has no serial-write command and never sends application payloads to the connected device. This gives us a safe first transport layer for observing boot logs, firmware output, and future protocol characterization without treating draft packet layouts as a production protocol.

## Prerequisites

- Rust stable toolchain and Cargo.
- Tauri 2 CLI.
- Platform webview/build dependencies.
- Python 3 for the static frontend development server.

For Ubuntu 24.04 / Debian-derived Linux, Tauri's current Linux prerequisites include WebKitGTK and GTK build libraries. A starting package set is:

```bash
sudo apt update
sudo apt install build-essential curl wget file libssl-dev libgtk-3-dev \
  libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev \
  libxdo-dev libudev-dev patchelf
```

Install the Rust toolchain using rustup, then install the Tauri CLI:

```bash
cargo install tauri-cli --version '^2' --locked
```

For other distributions, use the platform-specific prerequisites in the [Tauri v2 documentation](https://v2.tauri.app/start/prerequisites/).

**Dependency lockfile:** this scaffold does not yet check in `Cargo.lock`. Cargo generates one on the first build, but a release checkout should commit that generated file and use `--locked` in CI/builds so the Rust dependency graph is reproducible.

## Development

Terminal 1, from the repository root:

```bash
python3 -m http.server 8000
```

Terminal 2:

```bash
cd apps/desktop
cargo tauri dev
```

The desktop shell points its development webview at `http://localhost:8000/site/`. Its packaged frontend points directly at the repository's `site/` directory, so there is no second frontend build or duplicated UI source.

## Build

From `apps/desktop`:

```bash
cargo tauri build
```

Tauri writes platform bundle artifacts under `src-tauri/target/release/bundle/`. The exact package formats depend on the host operating system and installed packaging tools.

## USB serial monitor

Open the app's hazard-striped **Advanced workbench** to reveal **USB serial monitor**.

1. Connect the target using a known-good USB data cable.
2. Refresh the device list and select the correct serial endpoint.
3. Select the baud rate configured by the firmware (115200 is the initial UI default, not a protocol guarantee).
4. Choose **Connect read-only**.
5. Optionally start a JSONL capture. Captures are stored under the Tauri application data directory in `captures/`.
6. Disconnect before opening the same endpoint in another serial terminal.

The monitor displays received bytes as hexadecimal plus a printable preview. Each captured receive chunk includes a Unix-millisecond timestamp, byte count, port name, and raw bytes. Session metadata includes the actual selected baud rate.

**DTR note:** the Rust serialport API requests DTR preservation/low-on-open, but the serialport documentation specifically warns that Linux may assert DTR briefly while opening a port. Some ESP32 USB-to-UART paths interpret DTR/RTS transitions as reset/bootloader signals. Confirm this behavior on the actual USB interface before relying on uninterrupted capture.

Linux users may also need permission to access the serial device (commonly membership in the distribution's serial-device group, such as `uucp` or `dialout`). Re-login after changing group membership.

## Capture format

Each file is newline-delimited JSON:

- First record: `recordType=session`, `schema=mi50-serial-capture-v1`, start timestamp, port, and baud rate.
- Subsequent records: `recordType=rx`, device-to-host direction, timestamp, byte count, and raw bytes as uppercase hexadecimal.

There is deliberately no TX record type or serial transmit API in this milestone.

## Security and lifecycle

- Tauri commands are explicitly registered in Rust.
- The default window capability grants only `core:default`; no shell, arbitrary filesystem, or updater plugin is exposed to the webview.
- Serial access occurs only in the native backend after an explicit user action.
- Closing the native state stops the reader thread and flushes the active capture.
- The embedded fan hub, not this app, remains responsible for autonomous fan curves and thermal fail-safe behavior.

## Validation status

**Linux CI passed on 2026-11-30:** [workflow run 46479700155](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46479700155) completed Rust formatting, the two native backend unit tests, and the Tauri desktop `cargo check`, alongside the Python and browser suites.

This verifies the Linux source/build configuration, not physical hardware behavior. The implementation still requires testing against an actual ESP32-S3 serial endpoint, including DTR/reset behavior, device disconnect/reconnect, sustained data capture, and capture-file correctness. The current capture is raw transport observation, not decoded telemetry. No packaged installers or mobile binaries are published.
