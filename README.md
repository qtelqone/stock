# Q-Tel Q1 stock firmware backups, extraction, and factory restore

This repository holds the verification tooling, original `fstab`, and SHA-256 manifest for a complete, bit-for-bit verified factory backup of the Q-Tel Q1 (`k37m_m01c`, MediaTek MT6737M, build `M01C_XINGYU_V06_2025_06_24` / `RP1A.200720.011`).

Large binary partition dumps are distributed through GitHub Releases rather than tracked in git.

## contents

### tracked in git

| file | purpose |
|---|---|
| `recover_vendor_fec.py` | verifies AVB `dm-verity` SHA-256 hashtrees and recovers up to 2 corrupted blocks per RS(255,253) stripe |
| `fstab.mt6735.stock` | original encrypted stock `/vendor/etc/fstab.mt6735` (3.9 KB) |
| `SHA256SUMS.txt` | SHA-256 checksums for all stock binaries and `fstab.mt6735.stock` |

### distributed in release `v1.0`

| file | partition | size | notes |
|---|---|---|---|
| `boot_a.bin` | `boot_a` (`mmcblk0p7`) | 32 MB | stock Linux 4.19.127 kernel, DTB, and stock recovery-as-boot ramdisk (`AVBf` intact) |
| `vbmeta_a.bin` | `vbmeta_a` (`mmcblk0p25`) | 8 MB | OEM-signed top-level AVB 2.0 descriptor (`flags=0`, chains `boot`, `vbmeta_system`, `vbmeta_vendor`) |
| `lk_a.bin` | `lk_a` (`mmcblk0p5`) | 512 KB | stock `lk` bootloader (contains OEM RSA-2048 modulus at `0x6721c`) |
| `seccfg.bin` | `seccfg` (`mmcblk0p12`) | 512 KB | factory-blank (all zeros) security configuration (`unlocked: no`) |
| `nvram.bin` | `nvram` (`mmcblk0p2`) | 5 MB | calibration, IMEI, and radio NVRAM (device-specific; keep your own backup safe) |
| `proinfo.bin` | `proinfo` (`mmcblk0p1`) | 3 MB | device and board product info |
| `frp.bin` | `frp` (`mmcblk0p19`) | 1 MB | factory reset protection and OEM unlock flag |
| `para.bin` | `para` (`mmcblk0p6`) | 512 KB | bootloader control block (`misc`) |
| `qtelqone-stock-partitions-v1.0.tar.gz` | bundle | ~18 MB | convenience archive containing all 8 `.bin` files, `fstab.mt6735.stock`, and `SHA256SUMS.txt` |
| `stock_system_a.img` | `super -> system_a` | 1.19 GB | factory stock Android 11 system image (`AVBf` intact) |
| `stock_product_a.img` | `super -> product_a` | 630 MB | factory stock product image (`AVBf` intact) |
| `stock_vendor_a.img` | `super -> vendor_a` | 141 MB | factory stock vendor image, cryptographically verified (`0 / 35,274` SHA-256 block mismatches against OEM-signed `AVB0` root digest `41e5bccedb664cbce973ec483cf53ce3c2a3221598e7f4455e6c66bb7fdc2367`) |

## downloading and verifying release binaries

Download all release assets from `qtelqone/stock` into the repository root:

```bash
gh release download v1.0 -R qtelqone/stock -D .
```

Or download only the bundled small partitions archive plus the three dynamic partition images:

```bash
gh release download v1.0 -R qtelqone/stock \
  -p "qtelqone-stock-partitions-v1.0.tar.gz" \
  -p "stock_*.img" \
  -D .
tar -xzf qtelqone-stock-partitions-v1.0.tar.gz
```

Verify every file against the manifest before flashing:

```bash
sha256sum -c SHA256SUMS.txt
```

## extracting stock images from a live device

### prerequisites on a Linux host

```bash
sudo apt-get update && sudo apt-get install -y adb fastboot python3-venv python3-dev libusb-1.0-0-dev
git clone --depth 1 https://github.com/bkerler/mtkclient.git
cd mtkclient && python3 -m venv venv && ./venv/bin/pip install -r requirements.txt .
```

Stop `ModemManager` (`sudo systemctl stop ModemManager`) so it does not claim `/dev/ttyACM0` during Preloader enumeration.

### step 1a: dump physical partitions via Preloader (`mtkclient`)

Because the Q-Tel Q1 enumerates `MT65xx Preloader` (`0e8d:2000`) for roughly 2.8 seconds on every boot and has `SBC=False`, you can dump every physical partition even on a locked device:

```bash
mkdir -p stock_dump
# start mtkclient first, then run 'adb reboot' / 'fastboot reboot'
# or power off (pull/reinsert battery) and connect USB without holding any keys:
sudo /path/to/mtkclient/venv/bin/mtk r \
  seccfg,lk_a,vbmeta_a,boot_a,proinfo,nvram,frp,para \
  stock_dump/seccfg.bin,stock_dump/lk_a.bin,stock_dump/vbmeta_a.bin,stock_dump/boot_a.bin,stock_dump/proinfo.bin,stock_dump/nvram.bin,stock_dump/frp.bin,stock_dump/para.bin

# optional: dump the entire 2.5 GB super partition directly via Preloader
# sudo /path/to/mtkclient/venv/bin/mtk r super stock_dump/super.bin

# reboot cleanly out of legacy DA mode via hardware WDT reset (no battery pull required)
# uses unlock_q1_bootloader.py from https://github.com/qtelqone/bootloader
python3 /path/to/bootloader/unlock_q1_bootloader.py wdt-reboot --mtk-venv /path/to/mtkclient/venv
```

### step 1b: dump dynamic partitions (`system_a`, `vendor_a`, `product_a`) from TWRP

Once the bootloader is unlocked and TWRP (from `https://github.com/qtelqone/recovery`) is booted, TWRP exposes the logical partitions inside `super` under `/dev/block/mapper/`. Pull them before modifying anything:

```bash
adb devices -l   # confirm 'recovery'
adb pull /dev/block/mapper/system_a  stock_dump/stock_system_a.img
adb pull /dev/block/mapper/vendor_a  stock_dump/stock_vendor_a.img
adb pull /dev/block/mapper/product_a stock_dump/stock_product_a.img
```

Verify `stock_vendor_a.img` immediately:

```bash
python3 recover_vendor_fec.py --input stock_dump/stock_vendor_a.img --verify-only
```

## full factory restore and optional relock

Ensure all release files are downloaded and `sha256sum -c SHA256SUMS.txt` passes before flashing.

### step 2a: restore dynamic partitions in `fastbootd`

Boot into TWRP (`adb reboot recovery`), then enter userspace `fastbootd`:

```bash
adb reboot fastboot
fastboot getvar is-userspace   # must print: is-userspace: yes

fastboot flash system_a  stock_system_a.img
fastboot flash product_a stock_product_a.img
fastboot flash vendor_a  stock_vendor_a.img
```

### step 2b: restore stock boot, `vbmeta_a`, and wipe userdata in bootloader `fastboot`

```bash
fastboot reboot bootloader
fastboot devices -l

fastboot flash boot_a   boot_a.bin
fastboot flash vbmeta_a vbmeta_a.bin
fastboot erase userdata
fastboot erase metadata
```

If you want to stay unlocked on stock firmware, stop here and run `fastboot reboot` (or flash `vbmeta_disabled.bin` from `https://github.com/qtelqone/recovery` instead of `vbmeta_a.bin` if you plan to modify partitions).

### step 2c: relock the bootloader to factory `green` AVB state (optional)

Only run this after steps 2a and 2b have restored all five signed stock images (`system_a`, `product_a`, `vendor_a`, `boot_a`, `vbmeta_a`):

```bash
# start relock helper while triggering fastboot reboot to catch Preloader (0e8d:2000)
(sleep 4 && fastboot reboot bootloader) &
python3 /path/to/bootloader/unlock_q1_bootloader.py relock-factory \
  --mtk /path/to/mtkclient/venv/bin/mtk --seccfg seccfg.bin

# reboot cleanly via hardware WDT reset (no PMIC latch, no battery pull)
python3 /path/to/bootloader/unlock_q1_bootloader.py wdt-reboot --mtk-venv /path/to/mtkclient/venv
```

First boot of freshly wiped stock Android 11 takes roughly 3.5 to 4 minutes while FBE metadata encryption, F2FS formatting, and `dm-verity` verification complete, after which the device enumerates stock MTP (`0e8d:2008`, `Q-Tel Q1`). This restore, relock, and boot cycle has been verified live on hardware with:

- `ro.boot.verifiedbootstate = green`
- `ro.boot.flash.locked = 1`
- `ro.boot.vbmeta.device_state = locked`
- `sys.boot_completed = 1`
- `dm-verity` active on `/` (`dm-4`) and `/vendor` (`dm-5`) plus FBE-encrypted `/data` (`dm-9`)
- `fastboot getvar unlocked` -> `no`, `fastboot getvar secure` -> `yes`

Warning: never flash another unit's `nvram.bin` or `proinfo.bin` unless repairing corrupted IMEI or calibration data; keep those backups tied to your own device.

## using `recover_vendor_fec.py`

After `vendor_a` was temporarily resized and patched for unencrypted `/data`, `recover_vendor_fec.py` used the intact `dm-verity` SHA-256 hashtree (`0x89ca000..0x8ae2000`) to locate all 18 modified 4 KB blocks and mathematically reconstructed them bit-for-bit from the embedded Reed-Solomon RS(255,253) FEC (`0x8ae2000..0x8bfc000`).

Verify an image without modifying it:

```bash
python3 recover_vendor_fec.py --input stock_vendor_a.img --verify-only
```

Recover up to 2 corrupted 4 KB blocks per interleaved RS(255,253) stripe into a new file:

```bash
python3 recover_vendor_fec.py --input vendor_a.img --output stock_vendor_a.img
```

## related repositories

- bootloader unlock and relock tooling: https://github.com/qtelqone/bootloader
- TWRP recovery and disabled `vbmeta`: https://github.com/qtelqone/recovery
- LineageOS device configuration and builds: https://github.com/qtelqone/lineage
- Linux 4.19 kernel sources and patches: https://github.com/qtelqone/kernel
