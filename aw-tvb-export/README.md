# aw-tvb-export: maandexport naar de server

`aw-tvb-export` is het TVB-onderdeel van deze ActivityWatch-versie. Na afloop
van elke maand zet het de ActivityWatch-gegevens van die maand op de server,
in een eigen map per medewerker:

```
\\fileserver\ActivityWatch$\
└── YRodenburg\                      gebruikersnaam (Windows)
    └── 2026-11\                     maand
        └── TBG531\                  computernaam
            ├── activiteit.json              alle gegevens van de maand
            ├── per-dag.csv                  actieve en afwezige tijd per dag
            ├── per-applicatie.csv           actieve tijd per applicatie (hele maand)
            ├── per-dag-per-applicatie.csv   actieve tijd per applicatie per dag
            └── klaar.json                   export compleet + kerncijfers
```

Er is een map per computer, omdat iemand met een laptop en een vaste pc anders
twee exports in dezelfde map zou krijgen.

## Hoe het werkt

1. ActivityWatch (`aw-qt`) start `aw-tvb-export` automatisch, net als de watchers.
   Het onderdeel staat ook in het tray-menu bij *Modules*.
2. Twee minuten na het starten, en daarna elk uur, controleert het of er een
   afgesloten maand nog niet op de server staat (er is dan nog geen `klaar.json`).
3. Zo'n maand haalt het op bij de lokale ActivityWatch-server
   (`http://localhost:5600`), rekent de samenvattingen uit en schrijft de bestanden.
   `klaar.json` komt als laatste: zolang dat bestand ontbreekt, wordt het later
   opnieuw geprobeerd.
4. Is de server niet bereikbaar (thuis zonder VPN, pc uit op de 1e)? Dan gebeurt
   het bij de volgende controle. Tot 3 maanden terug wordt een gemiste maand
   nog ingehaald (instelbaar).

Maandgrenzen liggen in Nederlandse tijd: november loopt van 1 november 00:00 tot
1 december 00:00, ook rond de overgang van zomer- naar wintertijd. Een activiteit
die over middernacht of over de maandgrens loopt, wordt verdeeld.

### Wat telt als "actief"

*Actief* is de tijd dat iemand achter de pc zat (volgens `aw-watcher-afk`: niet
langer dan een paar minuten zonder toetsenbord of muis). *Actief per applicatie*
is de tijd dat die applicatie op de voorgrond stond **én** iemand actief was. Een
Excel-venster dat tijdens de lunch openstaat, telt dus niet mee. Dit is dezelfde
rekenwijze als *Top Applications* in ActivityWatch zelf.

### De bestanden

| Bestand | Inhoud |
| --- | --- |
| `per-dag.csv` | Datum, weekdag, actief (uren), afwezig (uren), eerste en laatste activiteit; onderaan het totaal |
| `per-applicatie.csv` | Applicatie, actief (uren) en aandeel in procenten, van groot naar klein |
| `per-dag-per-applicatie.csv` | Datum, applicatie, actief (minuten) |
| `activiteit.json` | Alle events van de maand per bucket, in het exportformaat van ActivityWatch. Is terug te importeren in ActivityWatch (*Settings > Import*) om de maand te bekijken |
| `klaar.json` | Gebruiker, computer, periode, totaal actieve uren, aantal events per bucket, versie |

De CSV-bestanden gebruiken een puntkomma en een decimale komma, zodat ze direct
goed openen in een Nederlandse Excel.

## Instellingen

In `aw-tvb-export.ini` (naast `aw-tvb-export.exe` in de installatiemap). De
installer vult de servermap in. Aanpassen kan met Kladblok; de export leest het
bestand bij elke controle opnieuw.

| Instelling | Standaard | Betekenis |
| --- | --- | --- |
| `servermap` | (leeg) | Map op de server, bijv. `\\fileserver\ActivityWatch$`. Leeg = er wordt niets geëxporteerd |
| `maanden_inhalen` | `3` | Hoeveel afgesloten maanden terug een ontbrekende export nog wordt ingehaald |
| `titels_meenemen` | `ja` | `nee` = vensterkoppen (documentnamen, onderwerpen van mails) weglaten en van URL's alleen het domein bewaren |
| `controle_interval_minuten` | `60` | Hoe vaak er gecontroleerd wordt |
| `server_url` | (leeg) | Alleen nodig als ActivityWatch niet op `http://localhost:5600` draait |

Een gebruiker kan een eigen bestand neerzetten in
`%LOCALAPPDATA%\activitywatch\activitywatch\aw-tvb-export\aw-tvb-export.ini`;
dat gaat voor. Het logbestand staat in
`%LOCALAPPDATA%\activitywatch\activitywatch\Logs\aw-tvb-export\`.

## Met de hand draaien

```
aw-tvb-export.exe --toon-instellingen        welke instellingen en mappen worden gebruikt
aw-tvb-export.exe --eenmalig                 één keer controleren en exporteren, dan stoppen
aw-tvb-export.exe --maand 2026-11            alleen november 2026 exporteren
aw-tvb-export.exe --maand 2026-11 --opnieuw  november opnieuw exporteren (overschrijft)
aw-tvb-export.exe --servermap D:\test         een andere map gebruiken, bijv. om te testen
```

`--eenmalig` is ook bruikbaar vanuit de Windows Taakplanner, als iemand het
onderdeel in het tray-menu heeft uitgezet.

## De servermap inrichten (IT)

- Maak een share, bijv. `\\fileserver\ActivityWatch$` (met `$` is hij verborgen
  in de netwerkomgeving).
- Rechten zo dat medewerkers alleen hun eigen map kunnen zien. Gebruikelijk:
  *Domain Users* mogen in de hoofdmap alleen *mappen maken* (deze map),
  *CREATOR OWNER* krijgt *volledig beheer* op submappen en bestanden, en alleen
  de mensen die de overzichten mogen inzien krijgen leesrechten op alles.
- Stil installeren met de servermap, bijv. via Intune:
  `activitywatch-tvb-...-setup.exe /VERYSILENT /SERVERMAP="\\fileserver\ActivityWatch$"`

## Ontwikkelen en testen

Alleen de standaardbibliotheek van Python (3.9 of nieuwer), dus geen extra pakketten:

```
cd aw-tvb-export
python -m unittest discover -s tests -t . -v
```

De tests starten een nagebootste ActivityWatch-server (`tests/nep_server.py`) en
exporteren naar een tijdelijke map. Ze controleren onder andere de maand- en
daggrenzen, het wegknippen van afwezige tijd en de CSV-opmaak.

Code:

| Bestand | Wat |
| --- | --- |
| `aw_tvb_export/cli.py` | Opdrachtregel en de lus die elk uur controleert |
| `aw_tvb_export/export.py` | Welke maanden, ophalen en bestanden schrijven |
| `aw_tvb_export/samenvatting.py` | Actieve tijd per dag en per applicatie uitrekenen |
| `aw_tvb_export/api.py` | REST-API van de lokale ActivityWatch-server |
| `aw_tvb_export/tijd.py` | Tijdstempels, maanden en dagen in lokale tijd |
| `aw_tvb_export/instellingen.py` | `aw-tvb-export.ini`, gebruikersnaam en computernaam |
