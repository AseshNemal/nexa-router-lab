# Nexa WebUI overlay

Offline research overlay for the Huawei B310s-925 WebUI tree.

## Contents

- `WebApp/common/html/nexa-info.html` — Nexa-branded system information page
- `WebApp/common/css/nexa-lab.css` — page styling
- `WebApp/common/js/nexa-info.js` — mock API consumer for local preview

## Use

```sh
python3 -B -m routerlab --device huawei-b310s-925-slt \
  --experiment nexa-webui --from-run b310s-925-21.321.03.01.1226 \
  --seed-overlay prototypes/nexa-webui-overlay
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment-apply nexa-webui
python3 -B -m routerlab --device huawei-b310s-925-slt --experiment-preview nexa-webui
python3 -B -m routerlab --device huawei-b310s-925-slt --webui-splice nexa-webui \
  "/absolute/path/to/B310s-925_UPDATE_21.321.03.01.1226.BIN"
```

Artifacts land under `.local/experiments/nexa-webui/` and are marked **NON-DEPLOYABLE**. The dashboard page is `html/nexa-info.html`.
