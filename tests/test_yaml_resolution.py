import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = Path("/Users/wesley/Desktop/Repos/AI_Skills/google-ads-api/scripts/_common.py")


def load_common_module():
    google_module = types.ModuleType("google")
    ads_module = types.ModuleType("google.ads")
    googleads_module = types.ModuleType("google.ads.googleads")
    client_module = types.ModuleType("google.ads.googleads.client")

    class FakeGoogleAdsClient:
        @staticmethod
        def load_from_storage(path):
            return path

    client_module.GoogleAdsClient = FakeGoogleAdsClient
    google_module.ads = ads_module
    ads_module.googleads = googleads_module
    googleads_module.client = client_module

    sys.modules["google"] = google_module
    sys.modules["google.ads"] = ads_module
    sys.modules["google.ads.googleads"] = googleads_module
    sys.modules["google.ads.googleads.client"] = client_module

    spec = importlib.util.spec_from_file_location("google_ads_common", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class FindYamlTests(unittest.TestCase):
    def setUp(self):
        self.module = load_common_module()

    def test_prefers_explicit_env_over_global_yaml(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            env_yaml = tmp / "env-google-ads.yaml"
            env_yaml.write_text("developer_token: env\n")
            global_yaml = tmp / ".google-ads.yaml"
            global_yaml.write_text("developer_token: global\n")

            with patch.dict(os.environ, {"GOOGLE_ADS_YAML": str(env_yaml)}, clear=False):
                with patch.object(self.module.pathlib.Path, "home", return_value=tmp):
                    found = self.module.find_yaml(__file__)

            self.assertEqual(found, env_yaml)

    def test_uses_global_yaml_when_env_not_set(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            global_yaml = tmp / ".google-ads.yaml"
            global_yaml.write_text("developer_token: global\n")
            cwd_yaml = tmp / "google-ads.yaml"
            cwd_yaml.write_text("developer_token: cwd\n")

            with patch.dict(os.environ, {}, clear=True):
                with patch.object(self.module.pathlib.Path, "home", return_value=tmp):
                    with patch.object(self.module.pathlib.Path, "cwd", return_value=tmp):
                        found = self.module.find_yaml(__file__)

            self.assertEqual(found, global_yaml)

    def test_exits_when_only_random_project_yaml_exists(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / "google-ads.yaml").write_text("developer_token: cwd\n")

            with patch.dict(os.environ, {}, clear=True):
                with patch.object(self.module.pathlib.Path, "home", return_value=tmp):
                    with patch.object(self.module.pathlib.Path, "cwd", return_value=tmp):
                        with self.assertRaises(SystemExit):
                            self.module.find_yaml(__file__)


if __name__ == "__main__":
    unittest.main()
