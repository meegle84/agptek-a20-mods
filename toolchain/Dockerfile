# MIPS16e compiler for the player's chip, and the emulator the tests run its code on.
FROM debian:13-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc-mipsel-linux-gnu libc6-dev-mipsel-cross qemu-user && rm -rf /var/lib/apt/lists/*
