"""Kleine client voor de REST-API van de lokale ActivityWatch-server.

Alleen de standaardbibliotheek, zodat de module los te testen en te bundelen is.
Werkt met zowel aw-server (Python) als aw-server-rust: beide bieden
``/api/0/buckets/`` en ``/api/0/buckets/<id>/events?start=&end=``.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Dict, List, Optional

from .tijd import als_utc_tekst


class ServerNietBereikbaar(Exception):
    """De lokale ActivityWatch-server draait (nog) niet of antwoordt niet."""


class ActivityWatchAPI:
    def __init__(self, basis_url: str, timeout: float = 120.0):
        self.basis_url = basis_url.rstrip("/")
        self.timeout = timeout

    def _get(self, pad: str, params: Optional[Dict[str, str]] = None) -> Any:
        url = f"{self.basis_url}/api/0/{pad}"
        if params:
            url += "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        verzoek = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(verzoek, timeout=self.timeout) as antwoord:
                return json.loads(antwoord.read().decode("utf-8"))
        except urllib.error.HTTPError as fout:
            raise ServerNietBereikbaar(f"ActivityWatch-server gaf HTTP {fout.code} op {url}") from fout
        except (urllib.error.URLError, OSError) as fout:
            raise ServerNietBereikbaar(f"ActivityWatch-server niet bereikbaar op {self.basis_url}: {fout}") from fout

    def info(self) -> Dict[str, Any]:
        return self._get("info")

    def buckets(self) -> Dict[str, Dict[str, Any]]:
        return self._get("buckets/")

    def events(self, bucket_id: str, van: datetime, tot: datetime) -> List[Dict[str, Any]]:
        """Alle events in de bucket die het venster [van, tot) raken.

        Geen ``limit`` meesturen: dan geven beide servers alle events terug
        (aw-server-rust accepteert ``limit=-1`` niet).
        """
        pad = "buckets/" + urllib.parse.quote(bucket_id, safe="") + "/events"
        return self._get(pad, {"start": als_utc_tekst(van), "end": als_utc_tekst(tot)})
