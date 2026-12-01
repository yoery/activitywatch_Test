"""Een nagebootste ActivityWatch-server voor de tests.

Geeft dezelfde antwoorden als aw-server en aw-server-rust op de drie
endpoints die aw-tvb-export gebruikt, en filtert events op ``start``/``end``
zoals de echte servers doen (een event telt mee als het het venster raakt).
"""

import json
import threading
import urllib.parse
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

from aw_tvb_export.tijd import parse_tijd


class NepActivityWatch:
    def __init__(self) -> None:
        self.buckets: Dict[str, Dict[str, Any]] = {}
        self.events: Dict[str, List[Dict[str, Any]]] = {}
        self.verzoeken: List[str] = []
        nep = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # stil in de testuitvoer
                pass

            def _antwoord(self, status: int, inhoud: Any) -> None:
                data = json.dumps(inhoud).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                nep.verzoeken.append(self.path)
                deel = urllib.parse.urlsplit(self.path)
                pad = urllib.parse.unquote(deel.path)
                params = dict(urllib.parse.parse_qsl(deel.query))
                if pad == "/api/0/info":
                    return self._antwoord(200, {"hostname": "NEP", "version": "v0.14.3"})
                if pad == "/api/0/buckets/":
                    return self._antwoord(200, nep.buckets)
                if pad.startswith("/api/0/buckets/") and pad.endswith("/events"):
                    if "limit" in params and params["limit"].startswith("-"):
                        return self._antwoord(400, {"message": "limit moet positief zijn (zoals aw-server-rust)"})
                    bucket_id = pad[len("/api/0/buckets/") : -len("/events")]
                    if bucket_id not in nep.buckets:
                        return self._antwoord(404, {"message": "bucket bestaat niet"})
                    start = parse_tijd(params["start"]) if "start" in params else None
                    eind = parse_tijd(params["end"]) if "end" in params else None
                    gevonden = []
                    for e in nep.events.get(bucket_id, []):
                        s = parse_tijd(e["timestamp"])
                        t = s + timedelta(seconds=e["duration"])
                        if (start is None or t >= start) and (eind is None or s <= eind):
                            gevonden.append(e)
                    gevonden.sort(key=lambda e: e["timestamp"], reverse=True)
                    return self._antwoord(200, gevonden)
                return self._antwoord(404, {"message": "onbekend pad"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def voeg_bucket_toe(self, bucket_id: str, soort: str, events: List[Dict[str, Any]]) -> None:
        self.buckets[bucket_id] = {
            "id": bucket_id,
            "created": "2026-01-01T00:00:00+00:00",
            "name": None,
            "type": soort,
            "client": bucket_id.split("_")[0],
            "hostname": "PC-TEST",
            "last_updated": "2026-12-01T00:00:00+00:00",
        }
        self.events[bucket_id] = events

    def __enter__(self) -> "NepActivityWatch":
        self.thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self.server.shutdown()
        self.server.server_close()


def event(tijd: str, duur: float, **data: Any) -> Dict[str, Any]:
    return {"id": abs(hash((tijd, duur))) % 100000, "timestamp": tijd, "duration": duur, "data": data}
