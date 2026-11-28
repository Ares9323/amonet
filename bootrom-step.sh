#!/bin/bash

set -e

cd modules

# The Lidar package carries the chain images beside the modules. Unattended
# runs (a piped installer, or --yes) skip the Enter prompt before the payload.
if [ -f ../bin/lidar-kaeru.bin ]; then
  args=("$@")
  if [ ! -t 0 ]; then
    args+=(--yes)
  fi
  exec python3 lidar_chain.py "${args[@]}"
fi

exec python3 main.py
