"""Offline mapping of modular customization surfaces."""

from pathlib import Path


def map_customizable_components(run_dir: Path) -> dict:
    app = run_dir / "APP"
    webui = run_dir / "WEBUI"
    configs = sorted(str(path.relative_to(app)) for path in app.glob("config/*/config.xml")) if app.is_dir() else []
    web_pages = []
    if webui.is_dir():
        html = webui / "WebApp/common/html"
        if html.is_dir():
            web_pages = sorted(path.name for path in html.glob("*.html*"))
    inventory = run_dir / "webui-api-inventory.json"
    endpoint_count = None
    if inventory.is_file():
        import json

        endpoint_count = json.loads(inventory.read_text(encoding="utf-8")).get("endpoint_count")

    sim_docs = {
        "stock_ui_endpoints": [
            "/api/pin/status",
            "/api/pin/simlock",
            "/api/pin/verify-simlock",
            "/api/pin/operate",
        ],
        "documented_carrier_options": [
            {
                "source_class": "community/blog",
                "claim": "modified unlocked firmware or NV write sequences for SLT B310s-925",
                "status": "unverified and outside lab safety boundaries",
            },
            {
                "source_class": "device WebUI",
                "claim": "SIM lock page accepts an unlock code via /api/pin/verify-simlock",
                "status": "static evidence only; authorized carrier unlock eligibility unverified",
            },
        ],
        "lab_policy": "Do not apply unofficial unlock firmware or NV patches in this phase.",
    }

    return {
        "schema_version": 1,
        "keep_separate": {
            "original_firmware": "recorded UPDATE.BIN sample outside Git",
            "custom_components": "prototypes/ and .local custom overlays only",
        },
        "app_config_modules": configs,
        "webui_pages": web_pages[:40],
        "webui_page_count": len(web_pages),
        "api_endpoint_count": endpoint_count,
        "independent_candidates": [
            {
                "component": "WEBUI static assets / config XML",
                "coupling": "served by APP/bin/webserver; no kernel change required",
                "packaging_blocker": "CPIO rebuild + Balong CRC rewrite + preserved Fastboot signature blob",
            },
            {
                "component": "APP config XML under APP/config/*",
                "coupling": "consumed by router/syswatch/netmgrd family",
                "packaging_blocker": "same as APP CPIO",
            },
            {
                "component": "custom ARM userspace under /app",
                "coupling": "requires matching ABI/libs or a static binary",
                "packaging_blocker": "no authorized install path verified",
            },
        ],
        "sim_management": sim_docs,
        "notes": [
            "Customization research stays offline; original firmware files are never modified in place.",
            "Mock WebUI preview is the safe place to explore UX/API behavior.",
        ],
    }
