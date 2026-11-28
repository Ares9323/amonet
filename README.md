# amonet

This is an exploit chain for some models of the Amazon Echo Show. It contains a MediaTek bootrom exploit and a Preloader exploit.

## Supported devices

| Device | Codename | Product | Installation instructions |
| --- | --- | --- | --- |
| Echo Show 5 1st Gen (2019) | checkers | AEOCH | https://xdaforums.com/t/unlock-root-twrp-unbrick-amazon-echo-show-5-1st-gen-2019-checkers.4762900/ |
| Echo Show 8 1st Gen (2019) | crown | AEOCW | https://xdaforums.com/t/unlock-root-twrp-unbrick-amazon-echo-show-8-1st-gen-2019-crown.4766687/ |
| Echo Show 5 2nd Gen (2021) | cronos | AEOCN | https://xdaforums.com/t/unlock-root-twrp-unbrick-amazon-echo-show-5-2nd-gen-2021-cronos.4772596/ |

## Lidar (Echo Plus 2nd Gen) transport

The MT8167 Lidar target loads its eMMC payload with the Kamakiri v1 transport
instead of the MT8163 GCPU patch. The host stops the watchdog, reads the BROM
usbdl pointer, rewrites the DA pointer through the vendor control-transfer
trick, writes `stage1.bin` to `0x100A00`, and lets stage1 stage and jump to the
payload at `0x201000`. The payload itself, its command protocol and the
`identify`/`read`/`write` safety gates are unchanged.

The transport uses the usbdl pointer `0xD2E4`, the byte helpers
`recv`@`0x5E99` and `send`@`0x5EB3`, and the `flush`@`0x7321`; all four were
read from this unit's BROM dump (`0x40`-`0xD884`). The DA pointer `0xD7AC` has
not been read from this unit: it comes from the aslater3 cupcake work on an
hwcode 0x8167 unit. The `identity` command must confirm the BROM version
before any write. The MT8163 target keeps its existing GCPU path and builds
no stage1.

On Linux, `cdc_acm` owns interface 0 of the `0e8d:0003` BROM, so the Kamakiri
control requests fail with EBUSY. The host therefore drives the BROM over pyusb
bulk endpoints (install `pyusb`), detaching `cdc_acm` for the session and
reattaching it on close. An explicit `--port` is matched to the same physical
USB device through its sysfs port path, never to whichever BROM is listed
first. Without `--port`, a single already attached BROM is tried once, because
an earlier payload session stays enumerated; if it does not answer the BROM
handshake the host waits for a freshly enumerated BROM and retries the
handshake once, before any payload is loaded. Set `AMONET_SERIAL=1` to force
the tty path instead; the Lidar commands refuse that fallback when pyusb is
missing, because their control requests need the claimed interface.

The SoC makefile enables stage1 by defining `STAGE1_ADDR`; `mt8167` does, so it
builds `payload.bin`, `pl.bin` and `stage1.bin`. The GNU cross compiler is used
when it is on `PATH`; otherwise the Makefile falls back to clang, ld.lld and
llvm-objcopy. Results land under `brom-payload/build/<soc>/`:

```sh
make -C brom-payload SOC=mt8167
```

The host looks for `stage1.bin` beside the file passed as `--payload`, then at
the built default path.

## Building and publishing the Lidar archive

The Lidar release is not a fastbrick ZIP. `makedist.sh lidar` stages the BROM
flow and the three chain images, then writes a deterministic archive with
sorted members and fixed metadata:

```sh
make -C brom-payload SOC=mt8167
./makedist.sh lidar
```

The result is `dist/lidar/amonet-lidar-v1.0.0.zip` (1,377,967 bytes), laid out
as:

```text
amonet/bootrom-step.sh
amonet/bin/preloader.img
amonet/bin/lidar-kaeru.bin
amonet/bin/tee-payload.bin
amonet/brom-payload/build/mt8167/payload.bin
amonet/modules/...
```

Maintainers attach that file to the `lidar-v1.0.0` GitHub release. Users
download it from:

```text
https://github.com/TomGrozev/amonet/releases/download/lidar-v1.0.0/amonet-lidar-v1.0.0.zip
```

Run `bash bootrom-step.sh` from the extracted `amonet/` tree with the unit in
MT8167 BROM. The script clears the preloader header in BOOT0 area 1, writes
Kaeru into `expdb` and Koboreru into `tee1`, writes the signed 2019 preloader
into BOOT0 area 1 with sector 0 last, and verifies each write by readback.
BOOT1 is never written. The last line it prints is
`AMONET LIDAR CHAIN WRITTEN`. LibreEcho verifies the archive and runs the same
script through its `--amonet-zip` option.

## Tests

The simulated-BROM tests need the reviewed backup directory in `LIDAR_BACKUP_DIR`:

```sh
LIDAR_BACKUP_DIR=/path/to/reviewed-backup python3 -m unittest discover -s tests -v
```

Tests that need the image skip with a printed reason when the variable is unset. The
`--simulate DIR` command option still takes an explicit directory.

## License

`brom-payload` includes code from Linux kernel, and is therefore licensed under GPLv2.

`pl-payload` is licensed under MIT.

`modules` is licensed under MIT.

`idmetool` is dual-licensed under BSD-3-Clause or GPLv2+; the payloads link it under the latter.

See LICENSE.MIT and LICENSE.GPL2 for more details.
