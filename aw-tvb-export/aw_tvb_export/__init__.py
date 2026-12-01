"""aw-tvb-export: zet de ActivityWatch-gegevens elke maand per medewerker op de server.

De module draait naast ActivityWatch (aw-qt start hem automatisch). Na afloop van
een maand haalt hij alle gegevens van die maand op bij de lokale aw-server en
schrijft ze naar ``<servermap>\\<gebruiker>\\<JJJJ-MM>\\<computer>\\``.
"""

__version__ = "1.0.0"
