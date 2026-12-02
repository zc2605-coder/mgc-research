"""Single-user, loopback-only query form. All data is loaded before serving."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import TCPServer
from urllib.parse import parse_qs, urlparse

from ..errors import PipelineError
from ..models import dumps
from .query import LocationQuery, search, select_tables
from .report import render


def make_server(db, documents, catalog, *, port: int = 8765) -> HTTPServer:
    class LocalHTTPServer(HTTPServer):
        def server_bind(self):
            # HTTPServer's reverse-DNS lookup can stall an otherwise offline demo.
            TCPServer.server_bind(self)
            self.server_name = "localhost"
            self.server_port = self.server_address[1]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host", "").split(":")[0] not in {"127.0.0.1", "localhost"}:
                self.send_error(403)
                return
            parsed = urlparse(self.path)
            if parsed.path != "/":
                self.send_error(404)
                return
            if len(self.path) > 4096:
                self.send_error(414)
                return
            params = parse_qs(parsed.query)
            place = params.get("place", [""])[0]
            candidate_id = params.get("candidate_id", [""])[0]
            try:
                results = [search(LocationQuery(place, params.get("country", [""])[0]), db,
                                  documents=documents, catalog=catalog)] if place else []
                if candidate_id and results:
                    result = results[0]
                    selected = [
                        candidate for candidate in result["candidates"]
                        if candidate["object_id"] == candidate_id
                ]
                    if selected:
                        result["candidates"] = selected
                        result["tables"] = select_tables(db, selected)
                as_json = params.get("format") == ["json"]
                body = dumps({"schema_version": "location-search/1", "results": results}) if as_json else render(results, interactive=True)
                code = 200
            except (PipelineError, ValueError) as exc:
                body, code, as_json = render(interactive=True, error=str(exc)), 400, False
            payload = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8" if as_json else "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            if as_json:
                self.send_header("Content-Disposition", 'attachment; filename="mgc-location-results.json"')
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            pass  # Query strings may contain unpublished research locations.

    return LocalHTTPServer(("127.0.0.1", port), Handler)
