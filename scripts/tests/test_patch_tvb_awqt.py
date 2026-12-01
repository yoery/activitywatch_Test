import importlib.util
import pathlib
import tempfile
import unittest

_PAD = pathlib.Path(__file__).resolve().parents[1] / "tvb" / "patch_tvb_awqt.py"
_spec = importlib.util.spec_from_file_location("patch_tvb_awqt", _PAD)
patcher = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(patcher)

# Zoals in aw-qt/aw_qt/config.py (aw-qt c31456c)
CONFIG = '''
default_config = """
[aw-qt]
autostart_modules = ["aw-server", "aw-watcher-afk", "aw-watcher-window"]
# Enable OS-level start-at-login on first launch
autostart_on_first_run = false

[aw-qt-testing]
autostart_modules = ["aw-server", "aw-watcher-afk", "aw-watcher-window"]
autostart_on_first_run = false
""".strip()
'''


class TestPatchTvbAwqt(unittest.TestCase):
    def test_voegt_module_toe_alleen_in_aw_qt(self):
        nieuw = patcher.patch(CONFIG)
        self.assertIn('[aw-qt]\nautostart_modules = ["aw-server", "aw-watcher-afk", "aw-watcher-window", "aw-tvb-export"]', nieuw)
        self.assertIn('[aw-qt-testing]\nautostart_modules = ["aw-server", "aw-watcher-afk", "aw-watcher-window"]\n', nieuw)

    def test_twee_keer_is_hetzelfde(self):
        eenmaal = patcher.patch(CONFIG)
        self.assertEqual(patcher.patch(eenmaal), eenmaal)

    def test_resultaat_is_geldige_toml_lijst(self):
        nieuw = patcher.patch(CONFIG)
        regel = next(r for r in nieuw.splitlines() if "aw-tvb-export" in r)
        self.assertTrue(regel.startswith("autostart_modules = [") and regel.endswith("]"))

    def test_onbekende_config_faalt(self):
        with self.assertRaises(ValueError):
            patcher.patch('default_config = """[aw-qt]\nautostart_on_first_run = false"""')

    def test_main_schrijft_bestand(self):
        with tempfile.TemporaryDirectory() as tmp:
            pad = pathlib.Path(tmp) / "config.py"
            pad.write_text(CONFIG, encoding="utf-8")
            self.assertEqual(patcher.main([str(pad)]), 0)
            self.assertIn("aw-tvb-export", pad.read_text(encoding="utf-8"))
            self.assertEqual(patcher.main([str(pad)]), 0)
            self.assertEqual(patcher.main([str(pathlib.Path(tmp) / "bestaat-niet.py")]), 1)


if __name__ == "__main__":
    unittest.main()
