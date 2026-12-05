"""Standalone Vercel handler, copied to api/live.py by the renderer."""

from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _rwadesk.live import respond, response

ASSETS = json.loads(Path(__file__).with_name("_live_assets.json").read_text(encoding="utf-8"))
state = {}


def fetch(path, **params):
    request = Request("https://pro-api.coingecko.com/api/v3" + path + "?" + urlencode(params),
                      headers={"accept": "application/json", "User-Agent": "rwa-desk/1",
                               "x-cg-pro-api-key": os.environ["COINGECKO_API_KEY"].strip()})
    with urlopen(request, timeout=8) as upstream:
        return upstream.status, json.loads(upstream.read().decode("utf-8"))


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not os.environ.get("COINGECKO_API_KEY", "").strip():
            result = response(503, {"error": "not configured"})
        else:
            result = respond(urlsplit(self.path).query, time.time(), fetch, state, ASSETS)
        status, headers, body = result
        encoded = json.dumps(body, allow_nan=False).encode("utf-8")
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        # Default access logs include arbitrary public query strings.
        pass
