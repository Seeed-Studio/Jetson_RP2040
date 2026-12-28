# Jetson_RP2040

RP2040 power-management firmware for the **Seeed reServer Industrial J401**. V1.6 adds I²C monitoring and signed A/B firmware updates while retaining the V1.5 SRAM startup and clock-stability work.

[![Latest release](https://img.shields.io/github/v/release/Seeed-Studio/Jetson_RP2040?label=latest%20release)](https://github.com/Seeed-Studio/Jetson_RP2040/releases/latest)

- **Firmware:** [GitHub Releases](https://github.com/Seeed-Studio/Jetson_RP2040/releases)
- **Installation and update guide:** [English](docs/SOP_EN.md) · [简体中文](docs/SOP.md)
- **Source:** [V1.6 OTA branch](https://github.com/Seeed-Studio/Jetson_RP2040/tree/feature/v1.6-i2c-ota)

## Choose the right firmware operation

| Situation | Image / command | Result |
|---|---|---|
| First installation or migration to V1.6 | `Jetson_RP2040_v1.6.uf2` | Installs the bootloader, Recovery and initial application image. Resets the flash layout and boot records. |
| Update an existing V1.6 installation | A newer signed `.ota` package with `rp2040-ctl upgrade` | Writes and verifies the inactive application slot. Activation waits for a safe board power cycle and explicit confirmation. |
| Restore V1.5 | `Jetson_RP2040_v1.5.uf2` | Restores the V1.5 image. I²C OTA support is no longer available. |

**The RP2040 controls Jetson power.** Before any full image installation or RP2040 reset, shut Jetson down safely. Do not reset the RP2040 while Jetson is running. A Linux reboot alone does not activate a pending RP2040 update. Follow the [SOP](docs/SOP_EN.md) and verify the device state before confirming a trial build.

V1.6 reports firmware version `0x16` over I²C. The management interface uses the board's `/dev/i2c-0` adapter and 7-bit address `0x42`. `rp2040-ctl` provides `info`, `status`, `slots`, `upgrade`, `verify`, `confirm`, `rollback` and related commands.

## Build from source

Use Pico SDK 1.3.0, Arm GNU Toolchain, CMake, Python 3 and the Python `cryptography` package. Set `PICO_SDK_PATH` to the SDK checkout. The OTA build requires an Ed25519 PEM private key kept outside the repository and output directory.

```bash
export PICO_SDK_PATH=/path/to/pico-sdk
tools/build_ota.sh /secure/path/signing.pem build-ota 6
(cd build-ota && sha256sum -c SHA256SUMS)
```

The final argument is the application Build ID. Assign a new, increasing ID for each firmware build. The script creates the full-install UF2, signed OTA package, public key and build manifest. Never commit or distribute the private key. Development and production must use separate keys. The V1.6 release image uses a development key and is intended for evaluation.

For install, update, recovery and troubleshooting steps, see the [English SOP](docs/SOP_EN.md).
