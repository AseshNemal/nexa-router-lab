# Independent WebUI / APP update research

Evidence classes: **static firmware**, **community tooling reports**, **lab policy**. This note does not authorize flashing.

## What the stock B310s-925 WebUI exposes

From firmware `21.321.03.01.1226` JavaScript and `authority.xml`:

- Update UX centers on `/api/online-update/*` and local-update pages.
- Observed endpoints include `check-new-version`, `status`, `configuration`, and related acknowledgement calls.
- No stock WebUI API was found that accepts a WEBUI-only CPIO as a first-class independent install package.
- Practical reading: the consumer WebUI update path expects a full vendor update package, not a lone `WEBUI.bin`.

## Flash-layout claims vs install interfaces

Community/Huawei partition tables for B31x-class devices list `webui` and `app` as independently upgradable flash partitions. That is a **flash-layout capability claim**, not proof that stock Local Update can install them alone.

Open-source / community tooling commonly:

1. split a full Balong UPDATE.BIN,
2. replace WEBUI (and sometimes APP/System) CPIO content,
3. reassemble a full BIN,
4. flash with download-mode or multicast tools.

Examples of that workflow appear in BalongFlash-based WEBUI mod tools and forum kitchens. Those workflows still ship a **full container** to the device in practice.

## Lab conclusion for this device sample

| Question | Current answer | Confidence |
| --- | --- | --- |
| Is WEBUI a separate archive in the update image? | Yes (`0x005b0000` CPIO) | verified offline |
| Can Nexa rebuild a WEBUI-only experimental payload? | Yes | verified offline |
| Can Nexa splice WEBUI into a full container dry-run with CRC rewrite? | Yes | verified offline |
| Does stock WebUI provide an official WEBUI-only installer? | Not observed | static evidence |
| Is full firmware package replacement the practical install path today? | Yes, based on stock UI + community tooling | medium |
| Are cryptographic signatures solved for modified containers? | No | verified gap |

## Compatibility requirements before any future install attempt

1. Exact device/model/hardware revision match.
2. Authenticated original image and rollback copy.
3. Proven recovery path for this hardware.
4. Understood signature acceptance for the produced package.
5. Explicit operator approval.

Until those gates pass, experimental spliced images remain **NON-DEPLOYABLE**.
