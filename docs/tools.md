# Analysis tools

The native Python pipeline covers partition splitting, the kernel image and the three CPIO archives. Its CPIO entry counts were independently checked with macOS `bsdtar -tf`.

For optional native signature checks, Homebrew publishes ARM64 Binwalk 3.1.0 bottles. With a trusted installation already available, run `binwalk --version` and `binwalk /absolute/path/to/partition.bin`. Review signatures against format headers before treating them as findings. The package availability was verified from Homebrew. Binwalk was unavailable locally during the offline run. [Homebrew formula](https://formulae.brew.sh/formula/binwalk)

The pinned BalongFlash source has a Linux serial backend and Linux device defaults. Its file-only map mode is separate from serial access in the source. A native ARM64 build was not verified, so the lab uses its own bounded native parser for this sample and keeps BalongFlash as an optional Lima cross-check. [Pinned source](https://github.com/forth32/balongflash/tree/bf43faa4b5f60205a7950b8ecee5fe81a3226239)

- **BalongFlash** is pinned to upstream commit `bf43faa4b5f60205a7950b8ecee5fe81a3226239`. The runners invoke its firmware map mode, `-m`, on the local image. Treat map output as parser interpretation. Use the Python report for stored payload boundaries because BalongFlash can show decompressed sizes. [Source and options](https://github.com/forth32/balongflash/blob/bf43faa4b5f60205a7950b8ecee5fe81a3226239/balong_flash.c)
- **Binwalk 3.1.0** is installed from the Rust package with its lockfile. The runner invokes signature scanning without extraction. A signature hit is a lead to corroborate with a format header or independent parser. [Upstream release](https://github.com/ReFirmLabs/binwalk/releases/tag/v3.1.0)
- **Ghidra** is a separate static analysis step. The documented baseline is Ghidra 12.2 with an ARM64 JDK 25. Download the official distribution and compare its SHA-256 with the digest on the release page. Create a non-shared project under `.local/ghidra/`. Import one identified executable or bounded segment at a time. Derive processor, endianness and load address from the executable header or independent evidence before interpreting disassembly. Keep firmware debugging and emulation outside this phase. [Release](https://github.com/NationalSecurityAgency/ghidra/releases/tag/Ghidra_12.2_build), [installation guide](https://github.com/NationalSecurityAgency/ghidra/blob/Ghidra_12.2_build/GhidraDocs/GettingStarted.md)

## Optional Lima fallback

Install Lima 2.x on macOS, then create a dedicated Ubuntu ARM64 guest. The guest has no host directory mounts and does not start a container runtime. [Lima startup flags](https://lima-vm.io/docs/reference/limactl_start/), [VZ backend](https://lima-vm.io/docs/config/vmtype/vz/)

```sh
brew install lima
limactl start --name=nexa-router-lab --vm-type=vz --arch=aarch64 \
    --cpus=2 --memory=3 --disk=16 --plain --mount-none template:ubuntu-24.04
limactl shell nexa-router-lab
```

Inside the guest, install the build dependencies and install Rustup from its official instructions. The guest needs network access for tool installation. [Rustup installer](https://rustup.rs/)

```sh
sudo apt-get update
sudo apt-get install -y build-essential git libfontconfig1-dev liblzma-dev pkg-config python3 zlib1g-dev
"$HOME/.cargo/bin/rustup" toolchain install 1.90.0 --profile minimal
"$HOME/.cargo/bin/cargo" +1.90.0 install binwalk --version '=3.1.0' --locked --jobs 2
git clone https://github.com/forth32/balongflash.git "$HOME/balongflash"
git -C "$HOME/balongflash" checkout --detach bf43faa4b5f60205a7950b8ecee5fe81a3226239
make -C "$HOME/balongflash" -j2
install -D "$HOME/balongflash/balong_flash" "$HOME/.local/bin/balong_flash"
mkdir -p "$HOME/nexa-lab/tools"
exit
```

From the macOS repository root, copy only the inspector, VM runner and standalone image into the local guest. [Lima file copy](https://lima-vm.io/docs/reference/limactl_copy/)

```sh
limactl copy -r ./routerlab 'nexa-router-lab:~/nexa-lab/'
limactl copy ./tools/scan-vm 'nexa-router-lab:~/nexa-lab/tools/'
limactl copy "/absolute/path/to/update.BIN" 'nexa-router-lab:~/nexa-lab/sample.bin'
limactl shell nexa-router-lab
```

In the guest, run the fixed commands. The runner checks the copied image before launching the analyzer as the guest user in a private network namespace with a read-only filesystem and private device namespace.

```sh
cd "$HOME/nexa-lab"
bash tools/scan-vm balong-map huawei-b310s-925-slt sample.bin
bash tools/scan-vm signatures huawei-b310s-925-slt sample.bin
```

## Ghidra on macOS

For Ghidra 12.2, install an ARM64 JDK 25 and the Xcode Command Line Tools. Build the macOS native components and launch from the verified distribution:

```sh
(
    set -e
    JAVA_HOME="$(/usr/libexec/java_home -F -v 25 -a arm64)"
    export JAVA_HOME
    "$JAVA_HOME/bin/java" -version
    cd "/absolute/path/to/ghidra"
    (cd support/gradle && ./gradlew buildNatives)
    ./ghidraRun
)
```
