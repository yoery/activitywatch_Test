"""Samenvatting van een maand: actieve tijd per dag en per applicatie.

ActivityWatch legt twee soorten gegevens vast die hier samenkomen:

* de afk-watcher (bucket-type ``afkstatus``) zegt wanneer iemand achter de pc zat
  (``not-afk``) en wanneer niet (``afk``);
* de venster-watcher (bucket-type ``currentwindow``) zegt welke applicatie op de
  voorgrond stond.

Actieve tijd per applicatie is de tijd dat een applicatie op de voorgrond stond
én iemand achter de pc zat. Zo telt een open Excel tijdens de lunch niet mee.
Dit is dezelfde rekenwijze als het overzicht "Top Applications" in ActivityWatch.
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta, tzinfo
from typing import Any, DefaultDict, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from .tijd import Maand, parse_tijd

Interval = Tuple[datetime, datetime]

TYPE_AFK = "afkstatus"
TYPE_VENSTER = "currentwindow"


class Gebeurtenis(NamedTuple):
    """Eén ActivityWatch-event, al bijgeknipt tot binnen de maand."""

    start: datetime
    eind: datetime
    data: Dict[str, Any]

    @property
    def seconden(self) -> float:
        return (self.eind - self.start).total_seconds()


def lees_gebeurtenissen(ruwe_events: Iterable[Dict[str, Any]], van: datetime, tot: datetime) -> List[Gebeurtenis]:
    """Zet events uit de REST-API om en knip ze bij tot het venster [van, tot).

    Een event dat over de maandgrens heen loopt telt alleen mee voor het deel
    binnen de maand; zo wordt niets dubbel geteld in twee maandexports.
    Events zonder duur (een losse hartslag) blijven bewaard als ze binnen het
    venster beginnen.
    """
    resultaat: List[Gebeurtenis] = []
    for ruw in ruwe_events:
        start = parse_tijd(str(ruw["timestamp"]))
        duur = float(ruw.get("duration") or 0.0)
        if duur < 0:
            continue
        eind = start + timedelta(seconds=duur)
        if duur == 0:
            if van <= start < tot:
                resultaat.append(Gebeurtenis(start, start, dict(ruw.get("data") or {})))
            continue
        if eind <= van or start >= tot:
            continue
        resultaat.append(Gebeurtenis(max(start, van), min(eind, tot), dict(ruw.get("data") or {})))
    resultaat.sort(key=lambda g: (g.start, g.eind))
    return resultaat


def voeg_samen(intervallen: Iterable[Interval]) -> List[Interval]:
    """Voeg overlappende of aansluitende intervallen samen; resultaat is gesorteerd."""
    samengevoegd: List[Interval] = []
    for start, eind in sorted((s, e) for s, e in intervallen if e > s):
        if samengevoegd and start <= samengevoegd[-1][1]:
            if eind > samengevoegd[-1][1]:
                samengevoegd[-1] = (samengevoegd[-1][0], eind)
        else:
            samengevoegd.append((start, eind))
    return samengevoegd


def doorsnijd(start: datetime, eind: datetime, samengevoegd: Sequence[Interval], begintijden: Sequence[datetime]) -> List[Interval]:
    """De stukken van [start, eind) die binnen de (samengevoegde) intervallen vallen.

    ``begintijden`` is de lijst met beginmomenten van ``samengevoegd``, voor
    snel zoeken; samengevoegde intervallen overlappen niet, dus ook hun
    eindmomenten zijn oplopend.
    """
    stukken: List[Interval] = []
    i = max(0, bisect_right(begintijden, start) - 1)
    while i < len(samengevoegd) and samengevoegd[i][0] < eind:
        s = max(start, samengevoegd[i][0])
        e = min(eind, samengevoegd[i][1])
        if e > s:
            stukken.append((s, e))
        i += 1
    return stukken


def splits_per_dag(start: datetime, eind: datetime, daggrenzen: Sequence[datetime]) -> List[Tuple[int, datetime, datetime]]:
    """Verdeel [start, eind) over de dagen van de maand: (dagindex, begin, einde)."""
    stukken: List[Tuple[int, datetime, datetime]] = []
    s = max(start, daggrenzen[0])
    eind = min(eind, daggrenzen[-1])
    while s < eind:
        i = bisect_right(daggrenzen, s) - 1
        e = min(eind, daggrenzen[i + 1])
        stukken.append((i, s, e))
        s = e
    return stukken


class DagRegel(NamedTuple):
    datum: date
    actief_seconden: float
    afwezig_seconden: float
    eerste_activiteit: Optional[datetime]
    laatste_activiteit: Optional[datetime]


class Samenvatting(NamedTuple):
    dagen: List[DagRegel]
    per_applicatie: List[Tuple[str, float]]
    per_dag_per_applicatie: List[Tuple[date, str, float]]
    totaal_actief_seconden: float
    bron_actieve_tijd: str


def _bucket_events(buckets: Dict[str, Dict[str, Any]], soort: str) -> List[Gebeurtenis]:
    events: List[Gebeurtenis] = []
    for bucket in buckets.values():
        if bucket.get("type") == soort:
            events.extend(bucket.get("gebeurtenissen", []))
    return events


def maak_samenvatting(buckets: Dict[str, Dict[str, Any]], maand: Maand, tz: Optional[tzinfo] = None) -> Samenvatting:
    """Reken de samenvatting uit.

    ``buckets`` heeft per bucket-id een dict met ten minste ``type`` en
    ``gebeurtenissen`` (een lijst :class:`Gebeurtenis`, al binnen de maand).
    """
    daggrenzen = maand.dag_begintijden(tz)
    aantal_dagen = len(daggrenzen) - 1

    afk_events = _bucket_events(buckets, TYPE_AFK)
    venster_events = _bucket_events(buckets, TYPE_VENSTER)

    if afk_events:
        bron = "afk-watcher"
        actief = voeg_samen((g.start, g.eind) for g in afk_events if g.data.get("status") == "not-afk")
        afwezig = voeg_samen((g.start, g.eind) for g in afk_events if g.data.get("status") == "afk")
    elif venster_events:
        # Zonder afk-watcher is de best mogelijke benadering: de tijd dat er een venster actief was.
        bron = "venster-watcher"
        actief = voeg_samen((g.start, g.eind) for g in venster_events)
        afwezig = []
    else:
        bron = "geen"
        actief, afwezig = [], []

    actief_per_dag = [0.0] * aantal_dagen
    afwezig_per_dag = [0.0] * aantal_dagen
    eerste: List[Optional[datetime]] = [None] * aantal_dagen
    laatste: List[Optional[datetime]] = [None] * aantal_dagen

    for start, eind in actief:
        for i, s, e in splits_per_dag(start, eind, daggrenzen):
            actief_per_dag[i] += (e - s).total_seconds()
            if eerste[i] is None or s < eerste[i]:  # type: ignore[operator]
                eerste[i] = s
            if laatste[i] is None or e > laatste[i]:  # type: ignore[operator]
                laatste[i] = e
    for start, eind in afwezig:
        for i, s, e in splits_per_dag(start, eind, daggrenzen):
            afwezig_per_dag[i] += (e - s).total_seconds()

    per_app: DefaultDict[str, float] = defaultdict(float)
    per_dag_app: DefaultDict[Tuple[int, str], float] = defaultdict(float)
    begintijden = [s for s, _ in actief]
    for g in venster_events:
        app = str(g.data.get("app") or "").strip() or "(onbekend)"
        stukken = doorsnijd(g.start, g.eind, actief, begintijden) if bron == "afk-watcher" else [(g.start, g.eind)]
        for s, e in stukken:
            for i, ds, de in splits_per_dag(s, e, daggrenzen):
                sec = (de - ds).total_seconds()
                per_app[app] += sec
                per_dag_app[(i, app)] += sec

    dagen = [
        DagRegel(
            date(maand.jaar, maand.maand, i + 1),
            actief_per_dag[i],
            afwezig_per_dag[i],
            eerste[i],
            laatste[i],
        )
        for i in range(aantal_dagen)
        if actief_per_dag[i] > 0 or afwezig_per_dag[i] > 0
    ]
    per_applicatie = sorted(((a, s) for a, s in per_app.items() if s > 0), key=lambda x: (-x[1], x[0].lower()))
    per_dag_per_applicatie = sorted(
        ((date(maand.jaar, maand.maand, i + 1), a, s) for (i, a), s in per_dag_app.items() if s > 0),
        key=lambda x: (x[0], -x[2], x[1].lower()),
    )
    return Samenvatting(
        dagen=dagen,
        per_applicatie=per_applicatie,
        per_dag_per_applicatie=per_dag_per_applicatie,
        totaal_actief_seconden=sum(actief_per_dag),
        bron_actieve_tijd=bron,
    )
