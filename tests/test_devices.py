import unittest

from routerlab.devices import PRIMARY_DEVICE_ID, on_device_capability_catalog


class DeviceCatalogTests(unittest.TestCase):
    def test_on_device_capability_catalog_includes_primary(self) -> None:
        catalog = on_device_capability_catalog()
        self.assertEqual(catalog["primary_device_id"], PRIMARY_DEVICE_ID)
        ids = {row["device_id"] for row in catalog["profiles"]}
        self.assertIn("huawei-b310s-925-slt-21.333", ids)
        self.assertIn("zlt-s50", ids)
        primary = next(
            row for row in catalog["profiles"] if row["device_id"] == PRIMARY_DEVICE_ID
        )
        self.assertTrue(primary["on_device_runtime"]["nexa_router_os_target"])


if __name__ == "__main__":
    unittest.main()
