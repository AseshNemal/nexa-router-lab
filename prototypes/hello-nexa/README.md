# hello-nexa

Seed userspace binary for **Nexa Router OS** on Balong Hi6921 CPE Linux.

Offline format/ABI checks only until an authorized on-device execution channel exists
(stock has none; gated `diagd` telnetd:8023 or a signed package are the candidates).

## Verified host-side build

```sh
cc -Wall -Wextra -O2 -o hello hello.c
./hello
```

## Cross-compile on Apple Silicon

Verified host path:

```sh
make arm-check
```

This builds a freestanding static ARM32 ELF with `clang -target armv7-linux-gnueabi` and links with Homebrew `arm-none-eabi-ld`. Offline checks confirm ELF32 little-endian ARM, type EXEC, not dynamically linked.

Extracted APP binaries on the router are ELF32 little-endian ARM and depend on vendor libraries such as `libplatform.so` and `libwebsdk.so` plus an Android-style `System/bin/linker`. A static freestanding binary avoids those libraries for format validation only. A future dynamically linked `/app` helper still needs a matching Bionic/vendor sysroot.

## Safety

Do not copy this binary onto the router, do not modify firmware packaging to include it, and do not bypass signature checks.
