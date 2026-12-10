"""Device adapters that bind verified samples and live diagnostics to platform rules."""

from routerlab.devices import huawei_b310s_925_slt, huawei_b310s_925_slt_21_333, zlt_s50

# Live primary first, then historical offline sample, then secondary CPE adapter.
DEVICES = {
    huawei_b310s_925_slt_21_333.DEVICE: huawei_b310s_925_slt_21_333,
    huawei_b310s_925_slt.DEVICE: huawei_b310s_925_slt,
    zlt_s50.DEVICE: zlt_s50,
}

PRIMARY_DEVICE_ID = huawei_b310s_925_slt_21_333.DEVICE


def on_device_capability_catalog() -> dict:
    """Summarize per-adapter Nexa Router OS / on-device runtime capability profiles."""
    profiles = []
    for device_id, module in DEVICES.items():
        runtime = getattr(module, "ON_DEVICE_RUNTIME", None)
        profiles.append({
            "device_id": device_id,
            "product_name": getattr(module, "PRODUCT_NAME", None),
            "primary_target": getattr(module, "PRIMARY_TARGET", False),
            "on_device_runtime": dict(runtime) if isinstance(runtime, dict) else None,
        })
    return {
        "schema_version": 1,
        "primary_device_id": PRIMARY_DEVICE_ID,
        "nexa_router_os_seed": "prototypes/nexa-router-os",
        "profiles": profiles,
    }
