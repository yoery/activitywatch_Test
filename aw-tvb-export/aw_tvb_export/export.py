"""De maandexport zelf: gegevens ophalen, samenvatten en op de server zetten.

Per medewerker, maand en computer komt er één map:

    <servermap>\\<gebruiker>\\<JJJJ-MM>\\<computer>\\
        activiteit.json              alle events van de maand (ActivityWatch-exportformaat)
        per-dag.csv                  actieve en afwezige tijd per dag
        per-applicatie.csv           actieve tijd per applicatie over de hele maand
        per-dag-per-applicatie.csv   actieve tijd per applicatie per dag
        klaar.json                   wordt als laatste geschreven: de export is compleet

Zolang ``klaar.json`` ontbreekt, wordt de maand bij de volgende controle opnieuw
geprobeerd (bijvoorbeeld als de server niet bereikbaar was buiten het netwerk).
"""

import csv
import io
import json
import logging
import os
import urllib.parse
from datetime import date, datetime, timezone, tzinfo
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional

from . import __version__
from .api import ActivityWatchAPI
from .samenvatting import Samenvatting, lees_gebeurtenissen, maak_samenvatting
from .tijd import WEEKDAGEN, Maand, afgesloten_maanden, als_utc_tekst, naar_lokaal

logger = logging.getLogger(__name__)

KLAAR = "klaar.json"
ACTIVITEIT = "activiteit.json"
PER_DAG = "per-dag.csv"
PER_APP = "per-applicatie.csv"
PER_DAG_APP = "per-dag-per-applicatie.csv"


class ServermapNietBereikbaar(Exception):
    """De servermap bestaat niet of is niet bereikbaar (bijvoorbeeld buiten het netwerk)."""


class ExportResultaat(NamedTuple):
    maand: Maand
    status: str  # "geexporteerd", "al-gedaan" of "geen-gegevens"
    map: Optional[Path]
    aantal_events: int = 0


def domein(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""


def zonder_titels(data: Dict[str, Any]) -> Dict[str, Any]:
    """Haal vensterkoppen weg en kort URL's in tot het domein."""
    schoon = {k: v for k, v in data.items() if k != "title"}
    if isinstance(schoon.get("url"), str):
        schoon["url"] = domein(schoon["url"])
    return schoon


def uren(seconden: float) -> str:
    """Uren met twee decimalen en een komma, zoals Excel in het Nederlands verwacht."""
    return f"{seconden / 3600:.2f}".replace(".", ",")


def minuten(seconden: float) -> str:
    return f"{seconden / 60:.1f}".replace(".", ",")


def _schrijf(pad: Path, inhoud: bytes) -> None:
    """Schrijf eerst naar een .part-bestand en hernoem dan, zodat er nooit een half bestand staat."""
    tijdelijk = pad.with_name(pad.name + ".part")
    with open(tijdelijk, "wb") as f:
        f.write(inhoud)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tijdelijk, pad)


def _csv(rijen: List[List[str]]) -> bytes:
    """CSV met puntkomma en BOM: opent direct goed in een Nederlandse Excel."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerows(rijen)
    return ("﻿" + buffer.getvalue()).encode("utf-8")


class Exporteur:
    def __init__(
        self,
        api: ActivityWatchAPI,
        servermap: str,
        gebruiker: str,
        computer: str,
        titels_meenemen: bool = True,
        tz: Optional[tzinfo] = None,
        klok: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.api = api
        self.servermap = servermap
        self.gebruiker = gebruiker
        self.computer = computer
        self.titels_meenemen = titels_meenemen
        self.tz = tz
        self.klok = klok

    def doelmap(self, maand: Maand) -> Path:
        return Path(self.servermap) / self.gebruiker / maand.label / self.computer

    def al_geexporteerd(self, maand: Maand) -> bool:
        return (self.doelmap(maand) / KLAAR).is_file()

    def controleer_servermap(self) -> None:
        if not self.servermap:
            raise ServermapNietBereikbaar("Er is geen servermap ingesteld (instelling 'servermap' in aw-tvb-export.ini).")
        if not Path(self.servermap).is_dir():
            raise ServermapNietBereikbaar(f"Servermap {self.servermap} is niet bereikbaar.")

    def controleer(self, maanden_inhalen: int) -> List[ExportResultaat]:
        """Exporteer elke afgesloten maand (tot ``maanden_inhalen`` terug) die nog niet op de server staat."""
        self.controleer_servermap()
        nu = naar_lokaal(self.klok(), self.tz)
        resultaten = []
        for maand in afgesloten_maanden(nu, maanden_inhalen):
            if self.al_geexporteerd(maand):
                resultaten.append(ExportResultaat(maand, "al-gedaan", self.doelmap(maand)))
            else:
                resultaten.append(self.exporteer_maand(maand))
        return resultaten

    def haal_maand_op(self, maand: Maand) -> Dict[str, Dict[str, Any]]:
        van, tot = maand.begin(self.tz), maand.einde(self.tz)
        buckets: Dict[str, Dict[str, Any]] = {}
        for bucket_id, meta in sorted(self.api.buckets().items()):
            ruw = self.api.events(bucket_id, van, tot)
            gebeurtenissen = lees_gebeurtenissen(ruw, van, tot)
            if not gebeurtenissen:
                continue
            bucket = {k: v for k, v in meta.items() if k not in ("events", "last_updated")}
            bucket.setdefault("id", bucket_id)
            bucket["gebeurtenissen"] = gebeurtenissen
            buckets[bucket_id] = bucket
        return buckets

    def exporteer_maand(self, maand: Maand, opnieuw: bool = False) -> ExportResultaat:
        self.controleer_servermap()
        doel = self.doelmap(maand)
        if self.al_geexporteerd(maand) and not opnieuw:
            return ExportResultaat(maand, "al-gedaan", doel)

        buckets = self.haal_maand_op(maand)
        aantal = sum(len(b["gebeurtenissen"]) for b in buckets.values())
        if aantal == 0:
            logger.info("Geen gegevens voor %s, niets geëxporteerd", maand)
            return ExportResultaat(maand, "geen-gegevens", None)

        samenvatting = maak_samenvatting(buckets, maand, self.tz)
        doel.mkdir(parents=True, exist_ok=True)
        # Bij opnieuw exporteren eerst het klaar-bestand weg: mislukt het halverwege,
        # dan wordt het bij de volgende controle opnieuw geprobeerd.
        klaar = doel / KLAAR
        if klaar.exists():
            klaar.unlink()

        _schrijf(doel / ACTIVITEIT, self._activiteit_json(buckets))
        _schrijf(doel / PER_DAG, self._per_dag_csv(samenvatting))
        _schrijf(doel / PER_APP, self._per_app_csv(samenvatting))
        _schrijf(doel / PER_DAG_APP, self._per_dag_app_csv(samenvatting))
        _schrijf(klaar, self._klaar_json(maand, buckets, samenvatting))
        logger.debug("Maand %s geëxporteerd naar %s (%d events)", maand, doel, aantal)
        return ExportResultaat(maand, "geexporteerd", doel, aantal)

    # --- bestanden -------------------------------------------------------

    def _activiteit_json(self, buckets: Dict[str, Dict[str, Any]]) -> bytes:
        """Zelfde opbouw als de export van ActivityWatch zelf, dus terug te importeren."""
        uitvoer: Dict[str, Any] = {}
        for bucket_id, bucket in buckets.items():
            meta = {k: v for k, v in bucket.items() if k != "gebeurtenissen"}
            meta["events"] = [
                {
                    "timestamp": als_utc_tekst(g.start),
                    "duration": round(g.seconden, 3),
                    "data": g.data if self.titels_meenemen else zonder_titels(g.data),
                }
                for g in bucket["gebeurtenissen"]
            ]
            uitvoer[bucket_id] = meta
        return json.dumps({"buckets": uitvoer}, ensure_ascii=False).encode("utf-8")

    def _tijd(self, dt: Optional[datetime], dag: date) -> str:
        if dt is None:
            return ""
        lokaal = naar_lokaal(dt, self.tz)
        # Actief tot middernacht: 24:00 op dezelfde dag, niet 00:00
        return "24:00" if lokaal.date() > dag else lokaal.strftime("%H:%M")

    def _per_dag_csv(self, s: Samenvatting) -> bytes:
        rijen = [["Datum", "Weekdag", "Actief (uren)", "Afwezig (uren)", "Eerste activiteit", "Laatste activiteit"]]
        for dag in s.dagen:
            rijen.append(
                [
                    dag.datum.isoformat(),
                    WEEKDAGEN[dag.datum.weekday()],
                    uren(dag.actief_seconden),
                    uren(dag.afwezig_seconden),
                    self._tijd(dag.eerste_activiteit, dag.datum),
                    self._tijd(dag.laatste_activiteit, dag.datum),
                ]
            )
        rijen.append(["Totaal", "", uren(s.totaal_actief_seconden), uren(sum(d.afwezig_seconden for d in s.dagen)), "", ""])
        return _csv(rijen)

    def _per_app_csv(self, s: Samenvatting) -> bytes:
        totaal = sum(sec for _, sec in s.per_applicatie) or 1.0
        rijen = [["Applicatie", "Actief (uren)", "Aandeel (%)"]]
        for app, sec in s.per_applicatie:
            rijen.append([app, uren(sec), f"{100 * sec / totaal:.1f}".replace(".", ",")])
        return _csv(rijen)

    def _per_dag_app_csv(self, s: Samenvatting) -> bytes:
        rijen = [["Datum", "Applicatie", "Actief (minuten)"]]
        for datum, app, sec in s.per_dag_per_applicatie:
            rijen.append([datum.isoformat(), app, minuten(sec)])
        return _csv(rijen)

    def _klaar_json(self, maand: Maand, buckets: Dict[str, Dict[str, Any]], s: Samenvatting) -> bytes:
        info = {
            "gebruiker": self.gebruiker,
            "computer": self.computer,
            "maand": maand.label,
            "periode": {"van": maand.begin(self.tz).isoformat(), "tot": maand.einde(self.tz).isoformat()},
            "geexporteerd_op": naar_lokaal(self.klok(), self.tz).isoformat(timespec="seconds"),
            "aw_tvb_export_versie": __version__,
            "titels_meegenomen": self.titels_meenemen,
            "actieve_tijd_bepaald_met": s.bron_actieve_tijd,
            "totaal_actief_uren": round(s.totaal_actief_seconden / 3600, 2),
            "dagen_met_activiteit": sum(1 for d in s.dagen if d.actief_seconden > 0),
            "buckets": {
                bucket_id: {"type": b.get("type"), "aantal_events": len(b["gebeurtenissen"])}
                for bucket_id, b in buckets.items()
            },
            "bestanden": [ACTIVITEIT, PER_DAG, PER_APP, PER_DAG_APP],
        }
        return json.dumps(info, ensure_ascii=False, indent=2).encode("utf-8")
