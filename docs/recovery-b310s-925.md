# Recovery research: Huawei B310s-925 (SLT)

This note separates **documented / vendor-visible procedures**, **community-reported methods**, and **lab assumptions**. Nothing here authorizes flashing or live modem changes.

## Device identity prerequisites

Before any recovery experiment:

1. Confirm the physical label/model is B310s-925 and record the board/hardware string (live unit: **WL1B310CM01**).
2. Confirm the running software version (**live: 21.333.01.32.1226**). Offline research sample `21.321.03.01.1226` is **not** a live rollback image.
3. Keep an offline copy of the authenticated **matching** UPDATE.BIN and its SHA-256 outside Git; register with `--register-rollback`.
4. Preserve device-unique persistent data if accessible through authorized interfaces only: IMEI/MEID labels, Wi-Fi defaults on the sticker, and any carrier unlock paperwork. NVRAM contents inside `Nvdload_R11` are opaque in this lab and must not be treated as a complete backup format.

## Documented / stock paths

| Method | What is known | Verification status |
| --- | --- | --- |
| WebUI local update | Stock UI exposes update flows (`online-update` / local update pages and `/api/online-update/*` endpoints in the extracted WebUI). | Static evidence in firmware WebUI; not exercised against hardware in this lab. |
| Carrier / Huawei support image | Official recovery expects a matching signed update package for the product build. | Package authenticity for third-party downloads is unverified unless independently hashed and traced to a trusted source. |
| Normal reboot / power cycle | Basic availability recovery only; does not repair a failed flash. | Common device behavior; not B310-specific proof. |

## Community-reported emergency paths (unverified here)

Public forum and blog posts describe:

- Multicast Upgrade Tool over LAN for CPE updates.
- USB download / “emergency” modes reached after opening the case and bridging boot test points, sometimes with a soldered USB connection (“HUAWEI Mobile Connect – 3G PC UI Interface”).
- Vendor or third-party downloaders (for example Balong USB Downloader / [balong-usbdload](https://github.com/forth32/balong-usbdload)) that speak a download-mode protocol.
- Modified “unlocked” firmware images and NV write sequences for SIM unlock.

These reports are **not** validated by Nexa Router Lab. Several threads also describe bricks after loading an incorrect `usbloader` or mismatched firmware — stock loaders may erase NVRAM/IMEI; patched **usblsafe**-class loaders are discussed as less destructive but still untested here. Treat them as risk signals, not runbooks. Offline Fastboot strings in this sample reference `at_godload` / USB FastBoot / dload NV paths; that does **not** mean LAN-accessible download mode on the stock unit.

## Compatibility validation before any future authorized write

Required offline checks already implemented or required by policy:

1. Exact sample identification by size and SHA-256.
2. Balong partition-chain parse with `HWEW11.1`.
3. Header CRC-16 and payload CRC-16 block validation.
4. Preservation of any embedded cryptographic signature blob (`0xffaaaffa` marker). This sample embeds a **3222-byte** signature region in the Fastboot payload.
5. Device/model/hardware string match from independent physical evidence.
6. A known-good rollback image and a tested recovery path **before** writing.

## Lab assumptions (explicitly unverified)

- Update-container offsets equal live flash layout: **false as a working assumption**; `M3Boot-ptable` and Fastboot strings describe flash names separately.
- CRC-16 validity implies device acceptance of a modified image: **false**; cryptographic signature verification is separate.
- Community unlock codes or NV patches are authorized: **not assumed**.
- Emergency USB download will recover every failure mode: **unverified**.

## Deployment prerequisites (future gate)

No deployable modified firmware is produced in this phase. A future gated workflow must independently:

- identify the connected device,
- validate signed image provenance,
- confirm hardware revision compatibility,
- prove backup/rollback and emergency recovery,
- obtain explicit operator approval.
