#!/bin/bash

set -e

VERSION=2.0.0
LIDAR_VERSION=1.0.0

# The Lidar archive has its own layout: the BROM flow installs the three images
# from amonet/bin/ directly, so there is no META-INF, gptfix or fastbrick part.
# Members are sorted with a fixed mtime and fixed permissions so two builds of
# the same inputs produce the same bytes.
build_lidar() {
  local ZIP_NAME="amonet-lidar-v${LIDAR_VERSION}.zip"
  local OUT="dist/lidar"
  local STAGE="${OUT}/full"

  if [ ! -f brom-payload/build/mt8167/payload.bin ] || \
     [ ! -f brom-payload/build/mt8167/stage1.bin ]; then
    # The Makefile prefers arm-none-eabi-gcc on PATH and the payload build is
    # the same one the BROM flow stages. It emits both payload.bin and the
    # stage1.bin the Kamakiri transport writes to 0x100A00.
    make -C brom-payload SOC=mt8167
  fi

  for f in bin/preloader.img bin/lidar-kaeru.bin bin/tee-payload.bin \
           brom-payload/build/mt8167/payload.bin \
           brom-payload/build/mt8167/stage1.bin; do
    if [ ! -f "$f" ]; then
      echo "error: $f is missing, refusing to build $ZIP_NAME" >&2
      return 1
    fi
  done

  rm -rf "$OUT"
  mkdir -p "$STAGE/amonet/bin" "$STAGE/amonet/modules" \
           "$STAGE/amonet/brom-payload/build/mt8167"
  cp bin/preloader.img bin/lidar-kaeru.bin bin/tee-payload.bin "$STAGE/amonet/bin/"
  cp modules/*.py "$STAGE/amonet/modules/"
  cp brom-payload/build/mt8167/payload.bin \
     brom-payload/build/mt8167/stage1.bin \
     "$STAGE/amonet/brom-payload/build/mt8167/"
  cp bootrom-step.sh "$STAGE/amonet/"

  python3 - "$STAGE" "$OUT/$ZIP_NAME" <<'PY'
import os
import sys
import zipfile

root, output = sys.argv[1], sys.argv[2]
names = []
for base, _dirs, files in os.walk(root):
    for name in files:
        names.append(os.path.relpath(os.path.join(base, name), root))
names.sort()

with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for name in names:
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.create_system = 3
        info.external_attr = (0o755 if name.endswith(".sh") else 0o644) << 16
        with open(os.path.join(root, name), "rb") as handle:
            archive.writestr(info, handle.read(), compresslevel=9)
PY

  echo "  -> ${OUT}/${ZIP_NAME}"
}

device_desc() {
  case "$1" in
    checkers) echo " - Amazon Echo Show 5 (2019 / 1st Gen) - " ;;
    crown)    echo " - Amazon Echo Show 8 (2019 / 1st Gen) - " ;;
    cronos)   echo " - Amazon Echo Show 5 (2021 / 2nd Gen) - " ;;
    *) return 1 ;;
  esac
}

device_type_id() {
  case "$1" in
    checkers) echo "A4ZP7ZC4PI6TO" ;;
    crown)    echo "A1Z88NGR2BK6A2" ;;
    cronos)   echo "A1XWJRHALS1REP" ;;
    *) return 1 ;;
  esac
}

if [ "${1:-}" = "lidar" ]; then
  if [ $# -ne 1 ]; then
    echo "error: the lidar archive is built on its own" >&2
    exit 1
  fi
  rm -rf dist
  build_lidar
  exit 0
fi

AVAILABLE=()
for d in bin/*/; do
  [ -d "$d" ] || continue
  AVAILABLE+=("$(basename "$d")")
done

if [ ${#AVAILABLE[@]} -eq 0 ]; then
  echo "error: no device directories found in bin/" >&2
  exit 1
fi

if [ $# -eq 0 ]; then
  DEVICES=("${AVAILABLE[@]}")
else
  DEVICES=("$@")
  for DEVICE in "${DEVICES[@]}"; do
    if [ ! -d "bin/${DEVICE}" ]; then
      echo "error: unknown device '${DEVICE}'" >&2
      echo "available: ${AVAILABLE[*]}" >&2
      exit 1
    fi
  done
fi

for DEVICE in "${DEVICES[@]}"; do
  if ! device_desc "${DEVICE}" >/dev/null; then
    echo "error: unregistered device '${DEVICE}', add it to device_desc in makedist.sh" >&2
    exit 1
  fi
  if ! device_type_id "${DEVICE}" >/dev/null; then
    echo "error: unregistered device '${DEVICE}', add it to device_type_id in makedist.sh" >&2
    exit 1
  fi
done

echo "building: ${DEVICES[*]}"

rm -rf dist

for DEVICE in "${DEVICES[@]}"; do
  DEVICE_DESC=$(device_desc "${DEVICE}")

  ZIP_NAME=amonet-${DEVICE}-v${VERSION}.zip
  OUT=dist/${DEVICE}

  mkdir -p ${OUT}/unlock/amonet/bin
  cp bin/${DEVICE}/{preloader.img,lk.bin,tz.img,tee-payload.bin,${DEVICE}-kaeru.bin,twrp.img} ${OUT}/unlock/amonet/bin/

  mkdir -p ${OUT}/unlock/amonet/modules
  cp modules/{common.py,gpt.py,handshake.py,handshake2.py,load_payload.py,logger.py,main.py,usb_channel.py} ${OUT}/unlock/amonet/modules/

  mkdir -p ${OUT}/unlock/amonet/brom-payload/build/mt8163
  cp brom-payload/build/mt8163/{payload.bin,pl.bin} ${OUT}/unlock/amonet/brom-payload/build/mt8163/

  cp {bootrom-step.sh,fastboot-step.sh,boot-fastboot.sh,boot-recovery.sh} ${OUT}/unlock/amonet/
  chmod +x ${OUT}/unlock/amonet/*.sh

  mkdir -p ${OUT}/unlock/META-INF/com/google/android
  cp META-INF/com/google/android/{update-binary,updater-script} ${OUT}/unlock/META-INF/com/google/android/

  printf 'DEVICE=%s\nDEVICE_DESC="%s"\nDEVICE_TYPE_ID=%s\n' "${DEVICE}" "${DEVICE_DESC}" "$(device_type_id "${DEVICE}")" > ${OUT}/unlock/amonet/device.prop

  mkdir -p ${OUT}/gptfix/amonet/bin
  cp gpt-fix.sh ${OUT}/gptfix/amonet/
  chmod +x ${OUT}/gptfix/amonet/gpt-fix.sh
  cp bin/${DEVICE}/gpt-${DEVICE}.bin ${OUT}/gptfix/amonet/bin/

  # one shared set of scripts, with the per device data in profile.{sh,ps1}
  cp bin/${DEVICE}/fastbrick*.img ${OUT}/unlock/amonet/bin/
  cp {fastbrick.sh,fastbrick.bat,fastbrick.ps1} ${OUT}/unlock/amonet/
  cp fastbrick/${DEVICE}/{profile.sh,profile.ps1} ${OUT}/unlock/amonet/
  chmod +x ${OUT}/unlock/amonet/fastbrick.sh

  set +e
  cp bin/fastboot* ${OUT}/unlock/amonet/bin/ 2>/dev/null || true
  cp bin/*.dll ${OUT}/unlock/amonet/bin/ 2>/dev/null || true
  cp bin/${DEVICE}/full*.img ${OUT}/unlock/amonet/bin/ 2>/dev/null || true
  set -e

  mkdir -p ${OUT}/full
  cp -r ${OUT}/unlock/* ${OUT}/full/

  for f in bin/preloader.img bin/lk.bin bin/tz.img bin/tee-payload.bin bin/${DEVICE}-kaeru.bin bin/twrp.img \
           device.prop fastbrick.sh fastbrick.bat fastbrick.ps1 profile.sh profile.ps1; do
    if [ ! -f ${OUT}/full/amonet/$f ]; then
      echo "error: ${OUT}/full/amonet/$f is missing, refusing to build $ZIP_NAME" >&2
      exit 1
    fi
  done

  if ! ls ${OUT}/full/amonet/bin/fastbrick*.img >/dev/null 2>&1; then
    echo "error: no fastbrick image in ${OUT}/full/amonet/bin, refusing to build $ZIP_NAME" >&2
    exit 1
  fi

  (cd ${OUT}/full && zip -qr ../${ZIP_NAME} amonet META-INF)
  mv ${OUT}/${ZIP_NAME} ${OUT}/full/${ZIP_NAME}

  echo "  -> ${OUT}/full/${ZIP_NAME}"
done
