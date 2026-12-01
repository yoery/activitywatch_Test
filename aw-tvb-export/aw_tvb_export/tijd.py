"""Tijdrekening: tijdstempels van ActivityWatch lezen en maand- en daggrenzen bepalen.

Maand- en daggrenzen liggen in lokale tijd (de tijdzone van de pc), zodat
"november" voor een medewerker in Nederland ook echt 1 november 00:00 tot
1 december 00:00 Nederlandse tijd is, inclusief zomer- en wintertijd.
Voor tests kan een vaste tijdzone worden meegegeven.
"""

import calendar
import re
from datetime import datetime, timedelta, timezone, tzinfo
from typing import List, NamedTuple, Optional

_ISO = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:[.,](\d+))?"
    r"(Z|z|[+-]\d{2}:?\d{2})?$"
)

WEEKDAGEN = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]


def parse_tijd(tekst: str) -> datetime:
    """Lees een ISO 8601-tijdstempel zoals aw-server en aw-server-rust die geven.

    Werkt ook op Python 3.9, dat ``Z`` en nanoseconden niet zelf kan lezen.
    Zonder tijdzone wordt UTC aangenomen (zo slaat ActivityWatch tijden op).
    """
    m = _ISO.match(tekst.strip())
    if not m:
        raise ValueError(f"Onbekend tijdformaat: {tekst!r}")
    jaar, maand, dag, uur, minuut, seconde, fractie, zone = m.groups()
    microseconden = int((fractie or "0")[:6].ljust(6, "0"))
    if zone is None or zone in ("Z", "z"):
        tz: tzinfo = timezone.utc
    else:
        teken = 1 if zone[0] == "+" else -1
        cijfers = zone[1:].replace(":", "")
        tz = timezone(teken * timedelta(hours=int(cijfers[:2]), minutes=int(cijfers[2:])))
    return datetime(
        int(jaar), int(maand), int(dag), int(uur), int(minuut), int(seconde), microseconden, tzinfo=tz
    )


def als_utc_tekst(dt: datetime) -> str:
    """Tijdstempel in UTC, in het formaat dat ActivityWatch zelf ook exporteert."""
    return dt.astimezone(timezone.utc).isoformat()


def naar_lokaal(dt: datetime, tz: Optional[tzinfo] = None) -> datetime:
    """Zet een tijd om naar lokale tijd (systeemtijdzone, of ``tz`` als die is gegeven)."""
    return dt.astimezone(tz) if tz is not None else dt.astimezone()


def lokale_middernacht(jaar: int, maand: int, dag: int, tz: Optional[tzinfo] = None) -> datetime:
    """00:00 lokale tijd op de gegeven datum, als tijd mét tijdzone."""
    naief = datetime(jaar, maand, dag)
    return naief.replace(tzinfo=tz) if tz is not None else naief.astimezone()


class Maand(NamedTuple):
    jaar: int
    maand: int

    @classmethod
    def uit_tekst(cls, tekst: str) -> "Maand":
        m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})\s*", tekst)
        if not m or not 1 <= int(m.group(2)) <= 12:
            raise ValueError(f"Maand moet de vorm JJJJ-MM hebben, bijvoorbeeld 2026-11 (kreeg {tekst!r})")
        return cls(int(m.group(1)), int(m.group(2)))

    @classmethod
    def van(cls, dt: datetime) -> "Maand":
        return cls(dt.year, dt.month)

    @property
    def label(self) -> str:
        return f"{self.jaar:04d}-{self.maand:02d}"

    def vorige(self) -> "Maand":
        return Maand(self.jaar - 1, 12) if self.maand == 1 else Maand(self.jaar, self.maand - 1)

    def volgende(self) -> "Maand":
        return Maand(self.jaar + 1, 1) if self.maand == 12 else Maand(self.jaar, self.maand + 1)

    @property
    def aantal_dagen(self) -> int:
        return calendar.monthrange(self.jaar, self.maand)[1]

    def begin(self, tz: Optional[tzinfo] = None) -> datetime:
        return lokale_middernacht(self.jaar, self.maand, 1, tz)

    def einde(self, tz: Optional[tzinfo] = None) -> datetime:
        """Eerste moment ná deze maand (1e van de volgende maand, 00:00 lokaal)."""
        return self.volgende().begin(tz)

    def dag_begintijden(self, tz: Optional[tzinfo] = None) -> List[datetime]:
        """Begin van elke dag in de maand plus het einde van de maand (lengte dagen + 1)."""
        grenzen = [lokale_middernacht(self.jaar, self.maand, d, tz) for d in range(1, self.aantal_dagen + 1)]
        grenzen.append(self.einde(tz))
        return grenzen

    def __str__(self) -> str:
        return self.label


def afgesloten_maanden(nu: datetime, aantal: int) -> List[Maand]:
    """De ``aantal`` laatste volledig afgelopen maanden, oudste eerst."""
    maanden: List[Maand] = []
    m = Maand.van(nu).vorige()
    for _ in range(max(0, aantal)):
        maanden.append(m)
        m = m.vorige()
    return list(reversed(maanden))
