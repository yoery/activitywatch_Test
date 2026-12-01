"""Instellingen van de maandexport.

De instellingen staan in ``aw-tvb-export.ini``. Er wordt op drie plekken gezocht;
een latere plek overschrijft een eerdere:

1. naast het programma (``<installatiemap>\\aw-tvb-export\\aw-tvb-export.ini``),
   hier zet de installer de servermap neer;
2. in de configuratiemap van de gebruiker
   (``%LOCALAPPDATA%\\activitywatch\\activitywatch\\aw-tvb-export\\aw-tvb-export.ini``);
3. het bestand uit de omgevingsvariabele ``AW_TVB_EXPORT_CONFIG`` (voor tests).
"""

import configparser
import getpass
import os
import platform
import re
import socket
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Sequence

SECTIE = "export"
BESTANDSNAAM = "aw-tvb-export.ini"

STANDAARD = {
    "servermap": "",
    "maanden_inhalen": "3",
    "titels_meenemen": "ja",
    "controle_interval_minuten": "60",
    "server_url": "",
}

_JA = {"ja", "j", "yes", "y", "true", "1", "aan"}
_NEE = {"nee", "n", "no", "false", "0", "uit"}


class Instellingen(NamedTuple):
    servermap: str
    maanden_inhalen: int
    titels_meenemen: bool
    controle_interval_minuten: int
    server_url: str
    gelezen_bestanden: List[str]


def programma_map() -> Path:
    """Map van het programma: naast de .exe (gebundeld) of de projectmap (broncode)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _activitywatch_basis(soort: str) -> Path:
    systeem = platform.system()
    if systeem == "Windows":
        basis = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "activitywatch" / "activitywatch"
        return basis / "Logs" if soort == "log" else basis
    if systeem == "Darwin":
        if soort == "log":
            return Path.home() / "Library" / "Logs" / "activitywatch"
        return Path.home() / "Library" / "Application Support" / "activitywatch"
    if soort == "log":
        return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "activitywatch" / "log"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "activitywatch"


def gebruikers_config_map() -> Path:
    return _activitywatch_basis("config") / "aw-tvb-export"


def log_map() -> Path:
    return _activitywatch_basis("log") / "aw-tvb-export"


def config_paden() -> List[Path]:
    paden = [programma_map() / BESTANDSNAAM, gebruikers_config_map() / BESTANDSNAAM]
    extra = os.environ.get("AW_TVB_EXPORT_CONFIG")
    if extra:
        paden.append(Path(extra))
    return paden


def _als_bool(waarde: str, sleutel: str) -> bool:
    w = waarde.strip().lower()
    if w in _JA:
        return True
    if w in _NEE:
        return False
    raise ValueError(f"Instelling {sleutel} moet ja of nee zijn (kreeg {waarde!r})")


def _als_getal(waarde: str, sleutel: str, minimum: int) -> int:
    try:
        getal = int(waarde.strip())
    except ValueError:
        raise ValueError(f"Instelling {sleutel} moet een getal zijn (kreeg {waarde!r})") from None
    if getal < minimum:
        raise ValueError(f"Instelling {sleutel} moet minstens {minimum} zijn (kreeg {getal})")
    return getal


def lees_instellingen(paden: Optional[Sequence[Path]] = None) -> Instellingen:
    parser = configparser.ConfigParser(inline_comment_prefixes=(";", "#"), interpolation=None)
    parser.read_dict({SECTIE: STANDAARD})
    gelezen: List[str] = []
    for pad in paden if paden is not None else config_paden():
        if pad.is_file():
            # utf-8-sig: ook een bestand dat Kladblok met BOM heeft opgeslagen werkt.
            parser.read(pad, encoding="utf-8-sig")
            gelezen.append(str(pad))
    sectie = parser[SECTIE]
    return Instellingen(
        servermap=sectie.get("servermap", "").strip().strip('"'),
        maanden_inhalen=_als_getal(sectie.get("maanden_inhalen", "3"), "maanden_inhalen", 1),
        titels_meenemen=_als_bool(sectie.get("titels_meenemen", "ja"), "titels_meenemen"),
        controle_interval_minuten=_als_getal(sectie.get("controle_interval_minuten", "60"), "controle_interval_minuten", 1),
        server_url=sectie.get("server_url", "").strip(),
        gelezen_bestanden=gelezen,
    )


_ONVEILIG = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def veilige_mapnaam(naam: str) -> str:
    """Maak een naam geschikt als mapnaam (ook op een Windows-share)."""
    schoon = _ONVEILIG.sub("_", naam).strip(" .")
    return schoon or "onbekend"


def huidige_gebruiker() -> str:
    """Windows-gebruikersnaam (zonder domein), bijvoorbeeld ``YRodenburg``."""
    naam = os.environ.get("USERNAME") if platform.system() == "Windows" else None
    if not naam:
        try:
            naam = getpass.getuser()
        except Exception:
            naam = "onbekend"
    return veilige_mapnaam(naam.split("\\")[-1])


def huidige_computer() -> str:
    naam = os.environ.get("COMPUTERNAME") if platform.system() == "Windows" else None
    return veilige_mapnaam(naam or socket.gethostname().split(".")[0])
