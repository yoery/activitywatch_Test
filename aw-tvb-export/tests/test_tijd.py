import unittest
from datetime import datetime, timedelta, timezone

from aw_tvb_export.tijd import Maand, afgesloten_maanden, als_utc_tekst, parse_tijd

CET = timezone(timedelta(hours=1))


class TestParseTijd(unittest.TestCase):
    def test_python_server_formaat(self):
        dt = parse_tijd("2026-11-03T08:15:30.123456+00:00")
        self.assertEqual(dt, datetime(2026, 11, 3, 8, 15, 30, 123456, tzinfo=timezone.utc))

    def test_rust_server_formaat_met_z_en_nanoseconden(self):
        dt = parse_tijd("2026-11-03T08:15:30.123456789Z")
        self.assertEqual(dt, datetime(2026, 11, 3, 8, 15, 30, 123456, tzinfo=timezone.utc))

    def test_zonder_fractie_en_met_offset(self):
        dt = parse_tijd("2026-11-03T09:00:00+01:00")
        self.assertEqual(dt, datetime(2026, 11, 3, 8, 0, tzinfo=timezone.utc))

    def test_zonder_tijdzone_is_utc(self):
        self.assertEqual(parse_tijd("2026-11-03T08:00:00").tzinfo, timezone.utc)

    def test_onzin_geeft_fout(self):
        with self.assertRaises(ValueError):
            parse_tijd("gisteren")

    def test_utc_tekst_terug_te_lezen(self):
        dt = datetime(2026, 11, 3, 9, 0, tzinfo=CET)
        self.assertEqual(als_utc_tekst(dt), "2026-11-03T08:00:00+00:00")
        self.assertEqual(parse_tijd(als_utc_tekst(dt)), dt)


class TestMaand(unittest.TestCase):
    def test_uit_tekst(self):
        self.assertEqual(Maand.uit_tekst("2026-11"), Maand(2026, 11))
        self.assertEqual(Maand.uit_tekst("2026-3").label, "2026-03")
        for fout in ("2026-13", "november", "2026/11", ""):
            with self.assertRaises(ValueError):
                Maand.uit_tekst(fout)

    def test_vorige_en_volgende_over_jaargrens(self):
        self.assertEqual(Maand(2026, 1).vorige(), Maand(2025, 12))
        self.assertEqual(Maand(2026, 12).volgende(), Maand(2027, 1))

    def test_grenzen_in_lokale_tijd(self):
        m = Maand(2026, 11)
        self.assertEqual(m.begin(CET), datetime(2026, 11, 1, tzinfo=CET))
        self.assertEqual(m.einde(CET), datetime(2026, 12, 1, tzinfo=CET))
        # 1 november 00:00 Nederlandse wintertijd is 31 oktober 23:00 UTC
        self.assertEqual(m.begin(CET).astimezone(timezone.utc), datetime(2026, 10, 31, 23, tzinfo=timezone.utc))

    def test_daggrenzen(self):
        grenzen = Maand(2026, 2).dag_begintijden(timezone.utc)
        self.assertEqual(len(grenzen), 29)  # 28 dagen + einde van de maand
        self.assertEqual(grenzen[-1], datetime(2026, 3, 1, tzinfo=timezone.utc))

    def test_systeemtijdzone_werkt(self):
        # Zonder tz de tijdzone van deze pc; begin en einde moeten een maand uit elkaar liggen.
        m = Maand(2026, 11)
        verschil = m.einde() - m.begin()
        self.assertTrue(timedelta(days=29, hours=22) <= verschil <= timedelta(days=30, hours=2))


class TestAfgeslotenMaanden(unittest.TestCase):
    def test_laatste_drie_oudste_eerst(self):
        nu = datetime(2026, 12, 1, 0, 5, tzinfo=CET)
        self.assertEqual(afgesloten_maanden(nu, 3), [Maand(2026, 9), Maand(2026, 10), Maand(2026, 11)])

    def test_over_jaargrens(self):
        nu = datetime(2027, 1, 15, tzinfo=CET)
        self.assertEqual(afgesloten_maanden(nu, 2), [Maand(2026, 11), Maand(2026, 12)])

    def test_lopende_maand_nooit(self):
        nu = datetime(2026, 11, 30, 23, 59, tzinfo=CET)
        self.assertNotIn(Maand(2026, 11), afgesloten_maanden(nu, 12))


if __name__ == "__main__":
    unittest.main()
