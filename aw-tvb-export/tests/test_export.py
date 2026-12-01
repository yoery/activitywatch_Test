import csv
import io
import json
import logging
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from aw_tvb_export import cli
from aw_tvb_export.api import ActivityWatchAPI, ServerNietBereikbaar
from aw_tvb_export.export import Exporteur, ServermapNietBereikbaar
from aw_tvb_export.instellingen import huidige_computer, huidige_gebruiker
from aw_tvb_export.tijd import Maand

from .nep_server import NepActivityWatch, event

UTC = timezone.utc
NU = lambda: datetime(2026, 12, 1, 9, 0, tzinfo=UTC)  # noqa: E731


def lees_csv(pad: Path):
    tekst = pad.read_bytes().decode("utf-8")
    assert tekst.startswith("﻿"), "CSV moet met BOM beginnen voor Excel"
    return list(csv.reader(io.StringIO(tekst[1:]), delimiter=";"))


def vul_werkdagen(nep: NepActivityWatch) -> None:
    afk, venster, web = [], [], []
    for dag in (2, 3):
        afk += [
            event(f"2026-11-0{dag}T08:00:00Z", 4 * 3600, status="not-afk"),
            event(f"2026-11-0{dag}T12:00:00Z", 1800, status="afk"),
            event(f"2026-11-0{dag}T12:30:00Z", 4.5 * 3600, status="not-afk"),
        ]
        venster += [
            event(f"2026-11-0{dag}T08:00:00.000000000Z", 2 * 3600, app="EXCEL.EXE", title="Begroting 2027.xlsx"),
            event(f"2026-11-0{dag}T10:00:00Z", 3 * 3600, app="chrome.exe", title="Salarisstrook - Intranet"),
            event(f"2026-11-0{dag}T13:00:00Z", 4 * 3600, app="OUTLOOK.EXE", title="Postvak IN"),
        ]
    web.append(event("2026-11-02T10:00:00Z", 600, url="https://intranet.tvb.example/hr/salaris?id=7", title="Salaris"))
    # loopt door tot in december: alleen het novemberdeel hoort in de export
    afk.append(event("2026-11-30T23:00:00Z", 7200, status="not-afk"))
    # lopende maand en de maand ervoor die al buiten 'maanden_inhalen' valt
    venster.append(event("2026-12-01T08:00:00Z", 600, app="EXCEL.EXE", title="December"))
    venster.append(event("2026-08-15T08:00:00Z", 600, app="EXCEL.EXE", title="Augustus"))
    nep.voeg_bucket_toe("aw-watcher-afk_PC-TEST", "afkstatus", afk)
    nep.voeg_bucket_toe("aw-watcher-window_PC-TEST", "currentwindow", venster)
    nep.voeg_bucket_toe("aw-watcher-web-chrome_PC TEST", "web.tab.current", web)


class ExportTestBasis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.servermap = Path(self.tmp.name) / "ActivityWatch$"
        self.servermap.mkdir()
        self.nep = NepActivityWatch().__enter__()
        vul_werkdagen(self.nep)

    def tearDown(self):
        self.nep.__exit__()
        self.tmp.cleanup()

    def exporteur(self, **kw) -> Exporteur:
        opties = dict(
            api=ActivityWatchAPI(self.nep.url, timeout=10),
            servermap=str(self.servermap),
            gebruiker="YRodenburg",
            computer="PC-TEST",
            tz=UTC,
            klok=NU,
        )
        opties.update(kw)
        return Exporteur(**opties)


class TestMaandExport(ExportTestBasis):
    def test_vorige_maand_komt_in_eigen_map(self):
        resultaten = self.exporteur().controleer(maanden_inhalen=3)
        self.assertEqual([(r.maand.label, r.status) for r in resultaten],
                         [("2026-09", "geen-gegevens"), ("2026-10", "geen-gegevens"), ("2026-11", "geexporteerd")])
        doel = self.servermap / "YRodenburg" / "2026-11" / "PC-TEST"
        self.assertEqual(resultaten[-1].map, doel)
        self.assertEqual(
            sorted(p.name for p in doel.iterdir()),
            ["activiteit.json", "klaar.json", "per-applicatie.csv", "per-dag-per-applicatie.csv", "per-dag.csv"],
        )
        # Lege maanden maken geen mappen aan
        self.assertEqual(sorted(p.name for p in (self.servermap / "YRodenburg").iterdir()), ["2026-11"])

    def test_activiteit_json_is_activitywatch_exportformaat(self):
        self.exporteur().controleer(3)
        data = json.loads((self.servermap / "YRodenburg" / "2026-11" / "PC-TEST" / "activiteit.json").read_text("utf-8"))
        self.assertEqual(set(data), {"buckets"})
        venster = data["buckets"]["aw-watcher-window_PC-TEST"]
        self.assertEqual(venster["type"], "currentwindow")
        self.assertNotIn("last_updated", venster)
        self.assertEqual(len(venster["events"]), 6)  # december en augustus vallen af
        self.assertEqual(venster["events"][0]["data"]["title"], "Begroting 2027.xlsx")
        afk = data["buckets"]["aw-watcher-afk_PC-TEST"]["events"]
        self.assertEqual(afk[-1]["duration"], 3600)  # 30 nov 23:00 tot de maandgrens
        self.assertIn("aw-watcher-web-chrome_PC TEST", data["buckets"])  # spatie in bucket-id gaat goed

    def test_per_dag_csv(self):
        self.exporteur().controleer(3)
        rijen = lees_csv(self.servermap / "YRodenburg" / "2026-11" / "PC-TEST" / "per-dag.csv")
        self.assertEqual(rijen[0], ["Datum", "Weekdag", "Actief (uren)", "Afwezig (uren)", "Eerste activiteit", "Laatste activiteit"])
        self.assertEqual(rijen[1], ["2026-11-02", "maandag", "8,50", "0,50", "08:00", "17:00"])
        self.assertEqual(rijen[2], ["2026-11-03", "dinsdag", "8,50", "0,50", "08:00", "17:00"])
        self.assertEqual(rijen[3], ["2026-11-30", "maandag", "1,00", "0,00", "23:00", "24:00"])
        self.assertEqual(rijen[-1][:3], ["Totaal", "", "18,00"])

    def test_per_applicatie_csv(self):
        self.exporteur().controleer(3)
        rijen = lees_csv(self.servermap / "YRodenburg" / "2026-11" / "PC-TEST" / "per-applicatie.csv")
        self.assertEqual(rijen, [
            ["Applicatie", "Actief (uren)", "Aandeel (%)"],
            ["OUTLOOK.EXE", "8,00", "47,1"],
            ["chrome.exe", "5,00", "29,4"],
            ["EXCEL.EXE", "4,00", "23,5"],
        ])

    def test_klaar_json(self):
        self.exporteur().controleer(3)
        info = json.loads((self.servermap / "YRodenburg" / "2026-11" / "PC-TEST" / "klaar.json").read_text("utf-8"))
        self.assertEqual(info["gebruiker"], "YRodenburg")
        self.assertEqual(info["maand"], "2026-11")
        self.assertEqual(info["totaal_actief_uren"], 18.0)
        self.assertEqual(info["dagen_met_activiteit"], 3)
        self.assertTrue(info["titels_meegenomen"])
        self.assertEqual(info["buckets"]["aw-watcher-window_PC-TEST"]["aantal_events"], 6)

    def test_geen_halve_bestanden(self):
        self.exporteur().controleer(3)
        self.assertEqual(list(self.servermap.rglob("*.part")), [])

    def test_tweede_controle_doet_niets(self):
        exp = self.exporteur()
        exp.controleer(3)
        voor = len(self.nep.verzoeken)
        resultaten = exp.controleer(3)
        self.assertEqual(resultaten[-1].status, "al-gedaan")
        # alleen de lege maanden worden opnieuw bekeken, november niet
        nieuwe = self.nep.verzoeken[voor:]
        self.assertTrue(any("start=2026-10-01" in v for v in nieuwe))
        self.assertFalse(any("start=2026-11-01" in v for v in nieuwe))

    def test_opnieuw_exporteren(self):
        exp = self.exporteur()
        exp.controleer(3)
        self.assertEqual(exp.exporteer_maand(Maand(2026, 11)).status, "al-gedaan")
        self.assertEqual(exp.exporteer_maand(Maand(2026, 11), opnieuw=True).status, "geexporteerd")

    def test_zonder_titels(self):
        self.exporteur(titels_meenemen=False).controleer(3)
        doel = self.servermap / "YRodenburg" / "2026-11" / "PC-TEST"
        tekst = (doel / "activiteit.json").read_text("utf-8")
        self.assertNotIn("Begroting", tekst)
        self.assertNotIn("Salaris", tekst)
        data = json.loads(tekst)
        self.assertEqual(data["buckets"]["aw-watcher-web-chrome_PC TEST"]["events"][0]["data"]["url"], "intranet.tvb.example")
        self.assertEqual(data["buckets"]["aw-watcher-window_PC-TEST"]["events"][0]["data"], {"app": "EXCEL.EXE"})
        self.assertFalse(json.loads((doel / "klaar.json").read_text("utf-8"))["titels_meegenomen"])

    def test_geen_limit_meegestuurd(self):
        # aw-server-rust weigert limit=-1; de nepserver doet dat ook
        self.exporteur().controleer(1)
        self.assertFalse(any("limit" in v for v in self.nep.verzoeken))


class TestFouten(ExportTestBasis):
    def test_servermap_niet_ingesteld(self):
        with self.assertRaises(ServermapNietBereikbaar):
            self.exporteur(servermap="").controleer(3)

    def test_servermap_niet_bereikbaar(self):
        with self.assertRaises(ServermapNietBereikbaar):
            self.exporteur(servermap=str(self.servermap / "bestaat-niet")).controleer(3)

    def test_activitywatch_draait_niet(self):
        self.nep.__exit__()
        with self.assertRaises(ServerNietBereikbaar):
            self.exporteur().controleer(3)
        self.assertFalse((self.servermap / "YRodenburg").exists())
        self.nep = NepActivityWatch().__enter__()  # voor tearDown


class TestOpdrachtregel(ExportTestBasis):
    """Draait het programma zoals een gebruiker het start, met de echte klok en tijdzone."""

    def setUp(self):
        super().setUp()
        self.logmap = Path(self.tmp.name) / "logs"
        self.ini = Path(self.tmp.name) / "aw-tvb-export.ini"
        self.ini.write_text(f"[export]\nservermap = {self.servermap}\n", encoding="utf-8")
        # Data midden in de vorige maand, zodat de test in elke tijdzone en op elke datum werkt.
        vorige = Maand.van(datetime.now()).vorige()
        midden = datetime(vorige.jaar, vorige.maand, 15, 12, tzinfo=UTC).isoformat()
        self.vorige = vorige
        self.nep.voeg_bucket_toe("aw-watcher-afk_PC-TEST", "afkstatus", [event(midden, 3600, status="not-afk")])
        self.nep.voeg_bucket_toe("aw-watcher-window_PC-TEST", "currentwindow", [event(midden, 3600, app="EXCEL.EXE")])
        self.nep.buckets.pop("aw-watcher-web-chrome_PC TEST")
        self.patches = [
            mock.patch("aw_tvb_export.instellingen.config_paden", return_value=[self.ini]),
            mock.patch("aw_tvb_export.cli.log_map", return_value=self.logmap),
        ]
        for p in self.patches:
            p.start()
        self.handlers = list(logging.getLogger().handlers)

    def tearDown(self):
        for h in logging.getLogger().handlers[:]:
            if h not in self.handlers:
                logging.getLogger().removeHandler(h)
                h.close()
        for p in self.patches:
            p.stop()
        super().tearDown()

    def test_eenmalig(self):
        self.assertEqual(cli.main(["--eenmalig", "--server-url", self.nep.url]), 0)
        doel = self.servermap / huidige_gebruiker() / self.vorige.label / huidige_computer()
        self.assertTrue((doel / "klaar.json").is_file())
        self.assertTrue((self.logmap / "aw-tvb-export.log").is_file())

    def test_losse_maand_en_opnieuw(self):
        self.assertEqual(cli.main(["--maand", self.vorige.label, "--server-url", self.nep.url]), 0)
        self.assertEqual(cli.main(["--maand", self.vorige.label, "--opnieuw", "--server-url", self.nep.url]), 0)

    def test_opnieuw_zonder_maand(self):
        self.assertEqual(cli.main(["--opnieuw"]), 2)

    def test_server_niet_bereikbaar_geeft_foutcode(self):
        self.assertEqual(cli.main(["--eenmalig", "--server-url", "http://127.0.0.1:9"]), 1)

    def test_toon_instellingen(self):
        with mock.patch("sys.stdout", new_callable=io.StringIO) as uit:
            self.assertEqual(cli.main(["--toon-instellingen"]), 0)
        self.assertIn(str(self.servermap), uit.getvalue())


if __name__ == "__main__":
    unittest.main()
