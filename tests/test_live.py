import inspect
import unittest

from routerlab.live import (
    B310S925_BAND_CLAIMS,
    CONNECTION_STATUS,
    LIVE_FORBIDDEN_POSTS,
    assess_extension_surface,
    build_carrier_unlock_checklist,
    interpret_huawei_lte_band_mask,
    load_api_seed_from_webui,
)


class LiveTests(unittest.TestCase):
    def test_connection_status_902_disconnected(self) -> None:
        self.assertIn("Disconnected", CONNECTION_STATUS["902"])

    def test_forbidden_includes_simlock_and_update_check(self) -> None:
        self.assertIn("/api/pin/verify-simlock", LIVE_FORBIDDEN_POSTS)
        self.assertIn("/api/online-update/check-new-version", LIVE_FORBIDDEN_POSTS)

    def test_api_seed_includes_connectivity_paths(self) -> None:
        seed = load_api_seed_from_webui()
        self.assertIn("/api/net/net-mode", seed)
        self.assertIn("/api/pin/simlock", seed)
        self.assertIn("/api/device/signal", seed)

    def test_extension_surface_probes_diag_telnet_port(self) -> None:
        source = inspect.getsource(assess_extension_surface)
        self.assertIn("8023", source)
        self.assertIn("diag_telnet", source)

    def test_band_claims_are_tdd_cpe_not_phone_fdd(self) -> None:
        self.assertEqual(B310S925_BAND_CLAIMS["cpe_duplex"], "TDD")
        self.assertIn("B40", B310S925_BAND_CLAIMS["cpe_public_listing_bands"])
        self.assertIn("41312", B310S925_BAND_CLAIMS["stock_operatorlist_plmn"])
        self.assertNotIn("slt_lk_public_expectation", B310S925_BAND_CLAIMS)

    def test_carrier_unlock_checklist_embeds_multi_sim_hardware(self) -> None:
        source = inspect.getsource(build_carrier_unlock_checklist)
        self.assertIn("multi_sim_hardware", source)
        self.assertIn("B310S925_BAND_CLAIMS", source)

    def test_lte_band_mask_all_ones_is_selection_not_hardware(self) -> None:
        parsed = interpret_huawei_lte_band_mask("7FFFFFFFFFFFFFFF")
        self.assertTrue(parsed["all_bands_selection"])
        self.assertEqual(parsed["bands"], [])
        sparse = interpret_huawei_lte_band_mask("18")  # bits for B4+B5 if 1-indexed
        self.assertFalse(sparse["all_bands_selection"])
        self.assertIn("B4", sparse["bands"])
        self.assertIn("B5", sparse["bands"])


if __name__ == "__main__":
    unittest.main()
