import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aw_tvb_export.instellingen import huidige_gebruiker, lees_instellingen, veilige_mapnaam


class TestInstellingen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.map = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def schrijf(self, naam: str, tekst: str, bom: bool = False) -> Path:
        pad = self.map / naam
        pad.write_bytes(((b"\xef\xbb\xbf") if bom else b"") + tekst.encode("utf-8"))
        return pad

    def test_standaardwaarden(self):
        inst = lees_instellingen([self.map / "bestaat-niet.ini"])
        self.assertEqual(inst.servermap, "")
        self.assertEqual(inst.maanden_inhalen, 3)
        self.assertTrue(inst.titels_meenemen)
        self.assertEqual(inst.controle_interval_minuten, 60)
        self.assertEqual(inst.gelezen_bestanden, [])

    def test_installer_bestand_met_commentaar_en_bom(self):
        pad = self.schrijf(
            "a.ini",
            "; door de installer gezet\n[export]\nservermap = \\\\tvb-fs01\\ActivityWatch$   ; share\n"
            "titels_meenemen = nee\n",
            bom=True,
        )
        inst = lees_instellingen([pad])
        self.assertEqual(inst.servermap, r"\\tvb-fs01\ActivityWatch$")
        self.assertFalse(inst.titels_meenemen)
        self.assertEqual(inst.gelezen_bestanden, [str(pad)])

    def test_later_bestand_wint(self):
        a = self.schrijf("a.ini", "[export]\nservermap = \\\\a\\share\nmaanden_inhalen = 6\n")
        b = self.schrijf("b.ini", "[export]\nservermap = \\\\b\\share\n")
        inst = lees_instellingen([a, b])
        self.assertEqual(inst.servermap, r"\\b\share")
        self.assertEqual(inst.maanden_inhalen, 6)

    def test_foute_waarden(self):
        for regel in ("titels_meenemen = misschien", "maanden_inhalen = nul", "controle_interval_minuten = 0"):
            pad = self.schrijf("fout.ini", f"[export]\n{regel}\n")
            with self.assertRaises(ValueError, msg=regel):
                lees_instellingen([pad])

    def test_meegeleverd_bestand(self):
        # Het bestand dat met de installer meegaat: geldig, en zonder servermap (die zet de installer).
        pad = Path(__file__).resolve().parents[1] / "aw-tvb-export.ini"
        inst = lees_instellingen([pad])
        self.assertEqual(inst.servermap, "")
        self.assertEqual((inst.maanden_inhalen, inst.titels_meenemen, inst.controle_interval_minuten), (3, True, 60))
        # De installer schrijft met Windows-functies die alleen ANSI goed aankunnen.
        pad.read_bytes().decode("ascii")

    def test_zoals_installer_het_schrijft(self):
        # Inno Setup [INI] vervangt de regel door 'servermap=<waarde>' zonder spaties.
        tekst = (Path(__file__).resolve().parents[1] / "aw-tvb-export.ini").read_text(encoding="ascii")
        tekst = tekst.replace("\nservermap =\n", "\nservermap=\\\\fileserver\\ActivityWatch$\n")
        inst = lees_instellingen([self.schrijf("installer.ini", tekst)])
        self.assertEqual(inst.servermap, r"\\fileserver\ActivityWatch$")

    def test_veilige_mapnaam(self):
        self.assertEqual(veilige_mapnaam("TVB\\jan:de/vries?"), "TVB_jan_de_vries_")
        self.assertEqual(veilige_mapnaam(" .. "), "onbekend")

    def test_gebruiker_zonder_domein(self):
        with mock.patch("aw_tvb_export.instellingen.platform.system", return_value="Windows"), \
             mock.patch.dict(os.environ, {"USERNAME": "YRodenburg"}):
            self.assertEqual(huidige_gebruiker(), "YRodenburg")
        with mock.patch("aw_tvb_export.instellingen.platform.system", return_value="Linux"), \
             mock.patch("aw_tvb_export.instellingen.getpass.getuser", return_value="TVB\\jdevries"):
            self.assertEqual(huidige_gebruiker(), "jdevries")


if __name__ == "__main__":
    unittest.main()
