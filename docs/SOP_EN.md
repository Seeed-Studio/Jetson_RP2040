# J401 RP2040 firmware installation and updates

English | [简体中文](SOP.md)

This guide covers the Seeed reServer Industrial J401 v11 with 512 KiB of RP2040 flash. Check the carrier board revision, save your work and schedule downtime before you start.

| Starting point | File | Procedure |
|---|---|---|
| First installation or migration from V1.5 | `Jetson_RP2040_v1.6.uf2` | Follow section 1. |
| V1.6 OTA bootloader already installed | A newer `.ota` build signed with the matching key | Follow sections 2–4. |
| Restore V1.5 | `Jetson_RP2040_v1.5.uf2` | Follow section 1. Restoring V1.5 disables I²C updates. |

## 1. Install a full image

Download the appropriate UF2 from [GitHub Releases](https://github.com/Seeed-Studio/Jetson_RP2040/releases). On your maintenance computer, run `sha256sum filename.uf2` and compare the result with the release checksum. The V1.6 image replaces the bootloader, Recovery, application slots and boot records. Back up the full flash first if you need to restore the previous state.

1. **The RP2040 controls power to Jetson.** Run `sudo sync && sudo systemctl poweroff` on Jetson. Verify that shutdown has completed. A disconnected SSH session alone does not establish that the system is off.
2. Follow the carrier board service instructions to enter **RP2040 BOOTSEL** mode. When the `RPI-RP2` drive appears on your maintenance computer, copy the UF2 to it. Wait for the write to finish and the drive to disconnect. Jetson Force Recovery cannot put the RP2040 into BOOTSEL mode.
3. If the board lacks an accessible RP2040 USB port or cannot enter BOOTSEL mode, have a technician flash it over SWD. Never write a UF2 file directly to flash as a raw binary.
4. Restore normal power. The V1.6 release starts in slot A with Build 006. Verify it using section 2. For V1.5, check normal power-on and shutdown instead.

## 2. Check the device from Jetson

Use the supplied tools directory or copy the entire [tools/](../tools/) directory to Jetson, preserving symbolic links and executable permissions. Install Python 3 and `python3-cryptography` if needed. Run the following commands from the tools directory. Use `sudo` if your account lacks device access.

```bash
./rp2040-ctl version
./rp2040-ctl slots
./rp2040-ctl status
```

The defaults are `/dev/i2c-0` and 7-bit address `0x42`. To specify a verified bus and address explicitly, run `./rp2040-ctl --bus 0 --addr 0x42 slots`. If the device does not respond, check the firmware version, permissions and bus mapping. Never force access to an address claimed by a kernel driver.

- `running` identifies the current slot. `confirmed` marks the accepted firmware. A `pending` candidate still needs confirmation.
- `inactive` means the slot has no current boot role. Use `./rp2040-ctl slots -v` for details or `./rp2040-ctl --json slots` for scripts.
- Record the build number. Different builds share the V1.6 version string.

## 3. Write the update to the spare slot

Place the signed update package and the trusted 32-byte public key, `ota_public.bin`, in the tools directory. The V1.6 release uses a development key. Its public key file has SHA-256 digest `8ed7761d3e6d6d8b0292ccc4795e70fbfbe9d12a1b38d4ed199dcb7cd89e9e5e`. For custom builds, use the corresponding public key. Renaming a UF2 file to `.ota` will not convert it.

For a routine update, check that the boot mode is `normal`, the running slot is confirmed and no update is pending. Keep power stable and run only one updater at a time.

```bash
./rp2040-ctl upgrade Jetson_RP2040_v1.6.ota
./rp2040-ctl slots
```

**STAGED SUCCESSFULLY (ACTIVATION PENDING)** means the updater wrote and verified the spare slot. The previous firmware is still running. If the command fails or stops early, inspect `./rp2040-ctl slots -v` and `./rp2040-ctl logs` before retrying or disconnecting power. Before the first trial boot, you can cancel with `./rp2040-ctl abort`.

## 4. Activate, confirm or roll back

Run `sudo sync && sudo systemctl poweroff`. Verify that Jetson has shut down, then disconnect and reconnect power to the entire board. Rebooting Linux alone cannot activate the RP2040 update.

Log back in to Jetson, return to the tools directory and run the following checks.

```bash
./rp2040-ctl slots
./rp2040-ctl version
./rp2040-ctl verify
```

**Confirm only after all checks pass.** Verify that the mode is `trial`, the running slot has changed, the build matches the intended update, verification succeeds and your applications work normally. Run `./rp2040-ctl confirm`. After **SUCCESS (CONFIRMED)**, run `./rp2040-ctl slots` and check for `normal` mode and both `running` and `confirmed` on the new slot.

**If the trial fails**, leave it unconfirmed. If Jetson is accessible, run `./rp2040-ctl rollback`, then repeat the safe shutdown and power cycle. After two unconfirmed trials, the next boot automatically restores the confirmed slot. Waiting for confirmation will not cut power to a running Jetson. Once you confirm a build, `rollback` cannot switch back to the previous slot.

In Recovery mode, install a signed package using section 3 and activate it as described above. If Jetson cannot start and you cannot recover safely, contact a service technician.

## 5. Build firmware from source

Use Pico SDK 1.3.0, Arm GNU 10.3.1, CMake, Python 3 and `cryptography`. Run these commands from the repository root after replacing the SDK and key paths. Store the Ed25519 private key in PEM format outside both the repository and the output directory.

```bash
export PICO_SDK_PATH=/path/to/pico-sdk
tools/build_ota.sh /secure/path/signing.pem build-ota 6
(cd build-ota && sha256sum -c SHA256SUMS)
```

The third argument sets the build number. Increment it for every new release. Never sign different firmware with the same build number.

| Output in `build-ota/` | Purpose |
|---|---|
| `Jetson_RP2040_v1.6.uf2` | Full installation with the selected build in slot A |
| `Jetson_RP2040_v1.6.ota` | Online update for that build |
| `ota_public.bin` | Public key to distribute with the client |
| Files with the `_factory` suffix | Development regression images that start with Build 001 |

Use separate development and production keys. Changing the trusted key requires a full installation. Never distribute private keys. Software signature checks on the RP2040 cannot prevent someone with physical access from rewriting the bootloader.
