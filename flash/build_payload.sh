#!/bin/sh
# Compile actions_flash's chip-side programs into build/payload. Needs Docker and vendor/actions_flash.
# No NAND erase or program command appears in these sources (audited at the commit below).
set -e
cd "$(dirname "$0")/.."
AUDITED=aad4d7cccf71affffb7d9b33e5b33bb6901f2167
if [ "$(git -C vendor/actions_flash rev-parse HEAD)" != $AUDITED ] ||
   ! git -C vendor/actions_flash diff --quiet HEAD; then
  echo "STOP: vendor/actions_flash is not the audited commit $AUDITED" >&2; exit 1
fi
docker build -q -t agptek-a20-mips16 - < toolchain/Dockerfile > /dev/null
mkdir -p build/payload
COPYFILE_DISABLE=1 tar cf - -C vendor/actions_flash payload | docker run --rm -i --network none agptek-a20-mips16 sh -c '
cd /tmp; tar xf - 2>/dev/null; cd payload
b() {
  P=mipsel-linux-gnu-
  ${P}gcc -mno-abicalls -fno-PIE -march=m4k -msoft-float -c $3.s -o s.o &&
  ${P}gcc -Os -std=c99 -Wall -Wextra -fno-PIE -ffreestanding -mno-abicalls -mips16 -march=m4k -msoft-float \
    -G0 -fno-strict-aliasing -c $1.c -o c.o &&
  ${P}gcc -march=m4k -msoft-float -no-pie -nostdlib -Wl,-T,simple.ld -Wl,-z,notext -Wl,--build-id=none \
    -Wl,--defsym,IMAGE_START=$2 -o $1.elf s.o c.o &&
  ${P}objcopy -O binary -R .bss $1.elf $1.bin
}
{ b adfus 0xbfc18000 adfus_asm && b nandhwsc 0xbfc1e000 start && b nandread 0xbfc1e000 start; } >&2 || exit 1
tar cf - *.bin' | tar xf - -C build/payload
