"""Opdrachtregel van aw-tvb-export.

Zonder opties blijft het programma draaien en controleert het elk uur of er een
afgesloten maand naar de server moet. Zo start ActivityWatch (aw-qt) het.
"""

import argparse
import logging
import logging.handlers
import sys
import time
from typing import List, Optional

from . import __version__
from .api import ActivityWatchAPI, ServerNietBereikbaar
from .export import Exporteur, ServermapNietBereikbaar
from .instellingen import Instellingen, huidige_computer, huidige_gebruiker, lees_instellingen, log_map
from .tijd import Maand

logger = logging.getLogger("aw_tvb_export")

#: Wachttijd na het starten, zodat aw-server eerst kan opstarten.
OPSTART_WACHTTIJD_SECONDEN = 120


def _maak_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="aw-tvb-export",
        description=(
            "Zet de ActivityWatch-gegevens van elke afgesloten maand in een map op de server: "
            "<servermap>\\<gebruiker>\\<JJJJ-MM>\\<computer>. Zonder opties blijft het programma "
            "draaien en controleert het regelmatig of er een maand te exporteren is."
        ),
    )
    p.add_argument("--eenmalig", action="store_true", help="één keer controleren en exporteren, daarna stoppen")
    p.add_argument("--maand", metavar="JJJJ-MM", help="alleen deze maand exporteren, bijvoorbeeld 2026-11")
    p.add_argument("--opnieuw", action="store_true", help="met --maand: ook exporteren als de maand al op de server staat")
    p.add_argument("--servermap", help="servermap voor deze keer (in plaats van de instelling)")
    p.add_argument("--server-url", help="adres van de ActivityWatch-server (standaard http://localhost:5600)")
    p.add_argument("--testing", action="store_true", help="de testomgeving van ActivityWatch gebruiken (poort 5666)")
    p.add_argument("--toon-instellingen", action="store_true", help="laat zien welke instellingen gebruikt worden en stop")
    p.add_argument("-v", "--verbose", action="store_true", help="meer meldingen tonen")
    p.add_argument("--version", action="version", version=f"aw-tvb-export {__version__}")
    return p


def _stel_logging_in(verbose: bool, testing: bool) -> None:
    niveau = logging.DEBUG if verbose else logging.INFO
    opmaak = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(niveau)
    # Bij een tweede aanroep (in tests) de vorige handlers van ons eerst weghalen.
    for oud in [h for h in root.handlers if getattr(h, "_aw_tvb_export", False)]:
        root.removeHandler(oud)
        oud.close()
    console = logging.StreamHandler()
    console.setFormatter(opmaak)
    console._aw_tvb_export = True  # type: ignore[attr-defined]
    root.addHandler(console)
    try:
        map_ = log_map()
        map_.mkdir(parents=True, exist_ok=True)
        naam = "aw-tvb-export-testing.log" if testing else "aw-tvb-export.log"
        bestand = logging.handlers.RotatingFileHandler(map_ / naam, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        bestand.setFormatter(opmaak)
        bestand._aw_tvb_export = True  # type: ignore[attr-defined]
        root.addHandler(bestand)
    except OSError as fout:
        logger.warning("Kan geen logbestand aanmaken: %s", fout)


def _maak_exporteur(args: argparse.Namespace, inst: Instellingen) -> Exporteur:
    server_url = args.server_url or inst.server_url or ("http://localhost:5666" if args.testing else "http://localhost:5600")
    return Exporteur(
        api=ActivityWatchAPI(server_url),
        servermap=args.servermap or inst.servermap,
        gebruiker=huidige_gebruiker(),
        computer=huidige_computer(),
        titels_meenemen=inst.titels_meenemen,
    )


def _toon_instellingen(args: argparse.Namespace, inst: Instellingen) -> int:
    exp = _maak_exporteur(args, inst)
    print(f"aw-tvb-export {__version__}")
    print(f"Gelezen instellingenbestanden: {', '.join(inst.gelezen_bestanden) or '(geen, standaardwaarden)'}")
    print(f"Servermap:              {exp.servermap or '(niet ingesteld)'}")
    print(f"ActivityWatch-server:   {exp.api.basis_url}")
    print(f"Gebruiker / computer:   {exp.gebruiker} / {exp.computer}")
    print(f"Maanden inhalen:        {inst.maanden_inhalen}")
    print(f"Titels meenemen:        {'ja' if inst.titels_meenemen else 'nee'}")
    print(f"Controle-interval:      {inst.controle_interval_minuten} minuten")
    if exp.servermap:
        print(f"Voorbeeld exportmap:    {exp.doelmap(Maand(2026, 11))}")
    return 0


def _eenmalig(exp: Exporteur, inst: Instellingen) -> int:
    for r in exp.controleer(inst.maanden_inhalen):
        if r.status == "geexporteerd":
            logger.info("%s: geëxporteerd naar %s (%d events)", r.maand, r.map, r.aantal_events)
        elif r.status == "al-gedaan":
            logger.debug("%s: stond al op de server", r.maand)
        else:
            logger.debug("%s: geen gegevens", r.maand)
    return 0


def _blijf_draaien(args: argparse.Namespace) -> int:
    logger.info("aw-tvb-export %s gestart; eerste controle over %d seconden", __version__, OPSTART_WACHTTIJD_SECONDEN)
    time.sleep(OPSTART_WACHTTIJD_SECONDEN)
    while True:
        interval = 60
        try:
            # Elke ronde opnieuw lezen: een aangepaste servermap werkt zonder herstart.
            inst = lees_instellingen()
            interval = inst.controle_interval_minuten
            _eenmalig(_maak_exporteur(args, inst), inst)
        except (ServermapNietBereikbaar, ServerNietBereikbaar) as fout:
            logger.warning("%s Volgende poging over %d minuten.", fout, interval)
        except Exception:
            logger.exception("Onverwachte fout bij de maandexport; volgende poging over %d minuten.", interval)
        time.sleep(interval * 60)


def main(argv: Optional[List[str]] = None) -> int:
    args = _maak_parser().parse_args(argv)
    if args.opnieuw and not args.maand:
        print("--opnieuw kan alleen samen met --maand", file=sys.stderr)
        return 2

    try:
        inst = lees_instellingen()
    except ValueError as fout:
        print(f"Fout in aw-tvb-export.ini: {fout}", file=sys.stderr)
        return 2

    if args.toon_instellingen:
        return _toon_instellingen(args, inst)

    _stel_logging_in(args.verbose, args.testing)
    try:
        if args.maand:
            r = _maak_exporteur(args, inst).exporteer_maand(Maand.uit_tekst(args.maand), opnieuw=args.opnieuw)
            meldingen = {
                "geexporteerd": f"{r.maand}: geëxporteerd naar {r.map} ({r.aantal_events} events)",
                "al-gedaan": f"{r.maand}: staat al op de server ({r.map}); gebruik --opnieuw om te overschrijven",
                "geen-gegevens": f"{r.maand}: geen gegevens, niets geëxporteerd",
            }
            logger.info(meldingen[r.status])
            return 0
        if args.eenmalig:
            return _eenmalig(_maak_exporteur(args, inst), inst)
        return _blijf_draaien(args)
    except (ServermapNietBereikbaar, ServerNietBereikbaar, ValueError) as fout:
        logger.error("%s", fout)
        return 1
    except KeyboardInterrupt:
        return 0
