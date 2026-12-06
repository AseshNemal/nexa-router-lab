# Huawei B310s-925 (SLT)

## Evidence from the supplied package

- The supplied release notes associate release 21.321.03.01.1226 with the B310s-925 product build V200R001B321D03SP01C1226 and identify the WL1B310CM hardware and Balong Hi6921 platform. These are statements in the package documentation. The physical unit has not been inspected.
- The 7z inventory contains release documentation, the standalone update image, and an online-update ZIP. The ZIP contains a full update image plus changelog and file-list XML metadata. The ZIP member and the streamed 7z image both matched the standalone image by SHA-256.
- The standalone image is 67,692,928 bytes and begins with the little-endian word `0x0000000d`. The device adapter records its SHA-256 and the hashes of the ZIP and 7z.
- The Balong header chain begins at file offset `0x5c`. The lab read 11 version-1 partition headers whose stored payload ranges fit within the file. The last range plus alignment padding reaches the file end. These are update container offsets. [Upstream header layout](https://github.com/forth32/balongflash/blob/bf43faa4b5f60205a7950b8ecee5fe81a3226239/ptable.h)
- Package authenticity, firmware signatures, the device's flash layout, boot chain and kernel configuration require separate verification. The physical router was outside this inspection.

## Native extraction results

| Partition | Stored bytes | Format and evidence |
| --- | ---: | --- |
| Fastboot | 176,018 | Raw payload with ARM branch words. Bootloader role is inferred from the partition code. |
| M3Boot_R11 | 5,140 | Opaque binary. M3 boot role is inferred from the partition code. |
| M3Boot-ptable | 2,048 | `pTableHead` metadata. The first matching upstream label is M3Boot-ptable. |
| Kernel_R11 | 5,450,798 | Huawei wrapper, ARM zImage and gzip member. The decompressed kernel contains the Linux 3.4.5 version marker. |
| VxWorks_R11 | 10,608,320 | `VXWORKS`-tagged payload. Modem RTOS role is inferred. |
| M3Image_R11 | 47,292 | `M3IMAGE`-tagged firmware. |
| DSP_R11 | 2,380,428 | `DSP`-tagged firmware. |
| Nvdload_R11 | 2,384,875 | `nv`-tagged records. Nonvolatile configuration role is inferred. |
| System | 26,915,840 | CPIO with 106 regular files. Includes BusyBox, userspace linker, startup scripts and networking programs. |
| APP | 10,637,312 | CPIO with 100 regular files. Includes ARM webserver, router, PPP and AT proxy programs. |
| WEBUI | 9,050,624 | CPIO with 845 regular files. Includes WebApp assets and webserver configuration. |

Partition names follow the upstream BalongFlash code table. The supplied images and all generated reports stay local. The System archive lists 72 symlinks, recorded in `architecture.json`. Archive contents show that programs are packaged. Their boot order, runtime activation and deployed mount layout remain unverified. [BalongFlash code table](https://github.com/forth32/balongflash/blob/bf43faa4b5f60205a7950b8ecee5fe81a3226239/ptable.c)

## Recovery and future work

Recovery is unverified for this hardware. Record the physical model and board revision from device documentation before paired analysis. Obtain the carrier or manufacturer recovery procedure and an independently authenticated recovery image before considering any write operation. Keep recovery material and any device-unique backups private. If a device fails during a later authorized experiment, stop further writes until the failure and recovery path are established.

Use verified executable metadata to guide future static analysis in Ghidra. Use that evidence to scope portable networking software, a boot-chain study and an isolated custom Linux feasibility experiment. Evaluate official carrier support for SIM unlocking on the stock firmware and document the supported workflow before considering firmware changes. SIM-lock behavior and unlock eligibility are unverified.
