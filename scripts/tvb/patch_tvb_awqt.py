#!/usr/bin/env python3
"""Laat aw-qt in de TVB-build ook aw-tvb-export automatisch starten.

Voegt ``aw-tvb-export`` toe aan ``autostart_modules`` in de [aw-qt]-sectie van
de standaardconfiguratie in aw_qt/config.py. De [aw-qt-testing]-sectie blijft
ongemoeid. aw-qt vindt de module zelf: hij zoekt in zijn eigen map naar
programma's die met ``aw-`` beginnen (ook in submappen zoals aw-tvb-export/).

Draai dit pas ná de tests van aw-qt en vóór ``make package`` (de tests van
aw-qt controleren de gewone standaardwaarden):

    python scripts/tvb/patch_tvb_awqt.py aw-qt/aw_qt/config.py

Stopt met een fout als de verwachte regel ontbreekt (andere aw-qt-versie),
zodat er nooit stilletjes een TVB-build zonder maandexport uitkomt.
Twee keer draaien is geen probleem.
"""

import pathlib
import re
import sys

MODULE = "aw-tvb-export"

# De autostart-regel direct onder [aw-qt] (niet die onder [aw-qt-testing]).
_REGEL = re.compile(r'(\[aw-qt\]\s*\n\s*autostart_modules\s*=\s*\[)([^\]\n]*)(\])')


def patch(tekst: str) -> str:
    m = _REGEL.search(tekst)
    if not m:
        raise ValueError("autostart_modules onder [aw-qt] niet gevonden in de standaardconfiguratie van aw-qt")
    modules = [s.strip().strip('"') for s in m.group(2).split(",") if s.strip()]
    if MODULE in modules:
        return tekst
    nieuw = ", ".join(f'"{x}"' for x in modules + [MODULE])
    return tekst[: m.start(2)] + nieuw + tekst[m.end(2) :]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("gebruik: patch_tvb_awqt.py <pad/naar/aw_qt/config.py>", file=sys.stderr)
        return 2
    pad = pathlib.Path(argv[0])
    try:
        tekst = pad.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"FOUT: {pad} niet gevonden - is de submodule aw-qt uitgecheckt?", file=sys.stderr)
        return 1
    try:
        nieuw = patch(tekst)
    except ValueError as fout:
        print(f"FOUT: {fout} ({pad})", file=sys.stderr)
        return 1
    if nieuw == tekst:
        print(f"{pad}: {MODULE} stond al in autostart_modules")
    else:
        pad.write_text(nieuw, encoding="utf-8")
        print(f"{pad}: {MODULE} toegevoegd aan autostart_modules van [aw-qt]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
