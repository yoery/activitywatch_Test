import unittest
from datetime import date, datetime, timedelta, timezone

from aw_tvb_export.samenvatting import (
    doorsnijd,
    lees_gebeurtenissen,
    maak_samenvatting,
    splits_per_dag,
    voeg_samen,
)
from aw_tvb_export.tijd import Maand

UTC = timezone.utc
NOV = Maand(2026, 11)
VAN, TOT = NOV.begin(UTC), NOV.einde(UTC)


def t(dag: int, uur: int, minuut: int = 0, maand: int = 11) -> datetime:
    return datetime(2026, maand, dag, uur, minuut, tzinfo=UTC)


def ev(start: datetime, eind: datetime, **data):
    return {"timestamp": start.isoformat(), "duration": (eind - start).total_seconds(), "data": data}


def buckets(afk=None, venster=None):
    b = {}
    if afk is not None:
        b["aw-watcher-afk_PC"] = {"type": "afkstatus", "gebeurtenissen": lees_gebeurtenissen(afk, VAN, TOT)}
    if venster is not None:
        b["aw-watcher-window_PC"] = {"type": "currentwindow", "gebeurtenissen": lees_gebeurtenissen(venster, VAN, TOT)}
    return b


class TestIntervallen(unittest.TestCase):
    def test_voeg_samen(self):
        res = voeg_samen([(t(1, 10), t(1, 11)), (t(1, 8), t(1, 9)), (t(1, 9), t(1, 9, 30)), (t(1, 10, 30), t(1, 12))])
        self.assertEqual(res, [(t(1, 8), t(1, 9, 30)), (t(1, 10), t(1, 12))])

    def test_voeg_samen_negeert_lege(self):
        self.assertEqual(voeg_samen([(t(1, 8), t(1, 8))]), [])

    def test_doorsnijd(self):
        actief = [(t(1, 8), t(1, 12)), (t(1, 13), t(1, 17))]
        starts = [s for s, _ in actief]
        self.assertEqual(doorsnijd(t(1, 11), t(1, 14), actief, starts), [(t(1, 11), t(1, 12)), (t(1, 13), t(1, 14))])
        self.assertEqual(doorsnijd(t(1, 12), t(1, 13), actief, starts), [])
        self.assertEqual(doorsnijd(t(1, 6), t(1, 7), actief, starts), [])

    def test_splits_per_dag(self):
        grenzen = NOV.dag_begintijden(UTC)
        stukken = splits_per_dag(t(3, 22), t(4, 2), grenzen)
        self.assertEqual(stukken, [(2, t(3, 22), t(4, 0)), (3, t(4, 0), t(4, 2))])


class TestLeesGebeurtenissen(unittest.TestCase):
    def test_knipt_op_maandgrens(self):
        res = lees_gebeurtenissen([ev(t(30, 23), t(1, 1, maand=12), status="not-afk")], VAN, TOT)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].eind, TOT)
        self.assertEqual(res[0].seconden, 3600)

    def test_event_van_vorige_maand_valt_af(self):
        res = lees_gebeurtenissen([ev(t(31, 8, maand=10), t(31, 9, maand=10), app="x")], VAN, TOT)
        self.assertEqual(res, [])

    def test_hartslag_zonder_duur_blijft(self):
        res = lees_gebeurtenissen([{"timestamp": t(5, 9).isoformat(), "duration": 0, "data": {}}], VAN, TOT)
        self.assertEqual(len(res), 1)


class TestSamenvatting(unittest.TestCase):
    def test_werkdag(self):
        s = maak_samenvatting(
            buckets(
                afk=[
                    ev(t(2, 8), t(2, 12), status="not-afk"),
                    ev(t(2, 12), t(2, 12, 30), status="afk"),
                    ev(t(2, 12, 30), t(2, 17), status="not-afk"),
                ],
                venster=[
                    ev(t(2, 8), t(2, 10), app="EXCEL.EXE", title="Begroting.xlsx"),
                    ev(t(2, 10), t(2, 13), app="chrome.exe", title="Intranet"),
                    ev(t(2, 13), t(2, 17), app="OUTLOOK.EXE", title="Postvak IN"),
                ],
            ),
            NOV,
            UTC,
        )
        self.assertEqual(s.bron_actieve_tijd, "afk-watcher")
        self.assertEqual(len(s.dagen), 1)
        dag = s.dagen[0]
        self.assertEqual(dag.datum, date(2026, 11, 2))
        self.assertEqual(dag.actief_seconden, 8.5 * 3600)
        self.assertEqual(dag.afwezig_seconden, 0.5 * 3600)
        self.assertEqual((dag.eerste_activiteit, dag.laatste_activiteit), (t(2, 8), t(2, 17)))
        # chrome stond tijdens de lunch op de voorgrond, maar dat telt niet mee
        self.assertEqual(s.per_applicatie, [("OUTLOOK.EXE", 4 * 3600), ("chrome.exe", 2.5 * 3600), ("EXCEL.EXE", 2 * 3600)])
        self.assertEqual(s.totaal_actief_seconden, 8.5 * 3600)

    def test_over_middernacht(self):
        s = maak_samenvatting(buckets(afk=[ev(t(3, 22), t(4, 2), status="not-afk")], venster=[]), NOV, UTC)
        self.assertEqual([(d.datum.day, d.actief_seconden) for d in s.dagen], [(3, 7200), (4, 7200)])

    def test_dubbele_afk_events_tellen_een_keer(self):
        s = maak_samenvatting(
            buckets(afk=[ev(t(2, 8), t(2, 10), status="not-afk"), ev(t(2, 9), t(2, 11), status="not-afk")]), NOV, UTC
        )
        self.assertEqual(s.totaal_actief_seconden, 3 * 3600)

    def test_zonder_afk_watcher_telt_venstertijd(self):
        s = maak_samenvatting(buckets(venster=[ev(t(2, 8), t(2, 9), app="EXCEL.EXE")]), NOV, UTC)
        self.assertEqual(s.bron_actieve_tijd, "venster-watcher")
        self.assertEqual(s.totaal_actief_seconden, 3600)
        self.assertEqual(s.per_applicatie, [("EXCEL.EXE", 3600)])

    def test_per_dag_per_applicatie(self):
        s = maak_samenvatting(
            buckets(
                afk=[ev(t(2, 8), t(2, 18), status="not-afk"), ev(t(3, 8), t(3, 18), status="not-afk")],
                venster=[ev(t(2, 8), t(2, 9), app="A"), ev(t(3, 8), t(3, 10), app="A"), ev(t(3, 10), t(3, 11), app="")],
            ),
            NOV,
            UTC,
        )
        self.assertEqual(
            s.per_dag_per_applicatie,
            [(date(2026, 11, 2), "A", 3600), (date(2026, 11, 3), "A", 7200), (date(2026, 11, 3), "(onbekend)", 3600)],
        )

    def test_lokale_dagen_in_wintertijd(self):
        cet = timezone(timedelta(hours=1))
        maand = Maand(2026, 11)
        van, tot = maand.begin(cet), maand.einde(cet)
        # 23:30 UTC op 2 november is 00:30 op 3 november in Nederland
        afk = [ev(t(2, 23, 30), t(3, 0, 30), status="not-afk")]
        s = maak_samenvatting({"afk": {"type": "afkstatus", "gebeurtenissen": lees_gebeurtenissen(afk, van, tot)}}, maand, cet)
        self.assertEqual([(d.datum.day, d.actief_seconden) for d in s.dagen], [(3, 3600)])

    def test_leeg(self):
        s = maak_samenvatting({}, NOV, UTC)
        self.assertEqual((s.dagen, s.per_applicatie, s.bron_actieve_tijd), ([], [], "geen"))


if __name__ == "__main__":
    unittest.main()
