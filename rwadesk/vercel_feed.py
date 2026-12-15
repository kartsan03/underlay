"""Standalone Vercel handler for /api/swaps, copied to api/swaps.py by the renderer."""

from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _rwadesk.feed import PUBLIC_RPCS, respond, rpc_over


URLS = tuple(u for u in (os.environ.get("SOLANA_RPC_URL", "").strip(),) if u) + PUBLIC_RPCS
SEED_FILE = Path(__file__).with_name("_feed_seed.json")
SEED_ROWS = {r["signature"]: r for r in json.loads(SEED_FILE.read_text(encoding="utf-8"))} if SEED_FILE.is_file() else {}
rpc = rpc_over(URLS)
state = {}


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, headers, body = respond(urlsplit(self.path).query, time.time(), rpc, state, SEED_ROWS)
        encoded = json.dumps(body, allow_nan=False).encode("utf-8")
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        pass
