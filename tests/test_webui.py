import gzip
import tempfile
import unittest
from pathlib import Path

from routerlab.webui import decompress_tree, inventory_apis


class WebuiTests(unittest.TestCase):
    def test_decompress_and_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "WEBUI"
            js = root / "WebApp/common/js"
            cfg = root / "WebApp/common/config/webserver"
            js.mkdir(parents=True)
            cfg.mkdir(parents=True)
            script = (
                "getAjaxData('api/user/state-login');\n"
                "saveAjaxData('api/user/login', xml);\n"
                "getAjaxData('api/pin/simlock');\n"
            )
            (js / "main.js.gz").write_bytes(gzip.compress(script.encode()))
            (cfg / "authority.xml").write_text(
                """
                <config>
                  <need_login_get_restful_list>
                    <uri>/api/device/information</uri>
                  </need_login_get_restful_list>
                  <not_need_login_post_restful_list>
                    <uri>/user/login</uri>
                  </not_need_login_post_restful_list>
                </config>
                """,
                encoding="utf-8",
            )
            preview = Path(tmp) / "preview"
            counts = decompress_tree(root, preview)
            self.assertEqual(counts["decompressed"], 1)
            self.assertTrue((preview / "WebApp/common/js/main.js").is_file())
            inventory = inventory_apis(root)
            paths = {row["path"] for row in inventory["endpoints"]}
            self.assertIn("/api/user/state-login", paths)
            self.assertIn("/api/user/login", paths)
            self.assertIn("/api/pin/simlock", paths)
            self.assertIn("/api/device/information", paths)
            self.assertGreaterEqual(inventory["endpoint_count"], 4)


if __name__ == "__main__":
    unittest.main()
