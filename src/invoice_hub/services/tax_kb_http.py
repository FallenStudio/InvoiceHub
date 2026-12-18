"""Short-lived HTTPS connections for explicit, validated public tax lookups."""
from __future__ import annotations

import select
import ssl
import threading
import time
from http.client import HTTPSConnection
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, Request

import certifi

MAX_IDLE = 4
IDLE_SECONDS = 30
Route = tuple[str, str]


class TaxKbConnections:
    """One idle socket per (official authority, proxy route), exclusive while borrowed."""

    def __init__(self) -> None:
        self._idle: dict[Route, tuple[float, HTTPSConnection]] = {}
        self._lock = threading.Lock()
        self._closed = False

    def take(self, route: Route) -> HTTPSConnection | None:
        with self._lock:
            now = time.monotonic()
            for key, (deadline, conn) in list(self._idle.items()):
                if deadline <= now:
                    del self._idle[key]
                    conn.close()
            entry = self._idle.pop(route, None)
        if entry is None:
            return None
        conn = entry[1]
        # EOF or unread bytes make this stream unsafe for another response.
        # Discard it before sending. Never replay a request after a failed send.
        try:
            if conn.sock and not conn.sock.pending() and not select.select([conn.sock], [], [], 0)[0]:
                return conn
        except (OSError, ValueError):
            pass
        conn.close()
        return None

    def release(self, route: Route, conn: HTTPSConnection) -> None:
        with self._lock:
            if self._closed or not conn.sock or route in self._idle:
                conn.close()
                return
            if len(self._idle) >= MAX_IDLE:
                self._idle.pop(next(iter(self._idle)))[1].close()
            self._idle[route] = (time.monotonic() + IDLE_SECONDS, conn)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for _, conn in self._idle.values():
                conn.close()
            self._idle.clear()


class TaxKbHTTPSHandler(HTTPSHandler):
    """One handler per hop. urllib still selects proxies and processes HTTP errors."""

    def __init__(self, pool: TaxKbConnections | None):
        self.tls_context = ssl.create_default_context(cafile=certifi.where())
        super().__init__(context=self.tls_context)
        self.pool = pool
        self.connection: HTTPSConnection | None = None

    def https_open(self, req: Request):
        # Keep authenticated proxy negotiation in urllib. Credentials and
        # client identity must never become part of a cached route.
        if not self.pool or req.has_header("Proxy-authorization"):
            return super().https_open(req)
        origin = urlsplit(req.full_url).netloc
        self.route = (origin, req.host)
        conn = self.pool.take(self.route)
        if conn is None:
            conn = HTTPSConnection(req.host, timeout=req.timeout, context=self.tls_context)
            if req.host != origin:
                conn.set_tunnel(origin)
        self.connection = conn
        conn.request(req.get_method(), req.selector, req.data, dict(req.header_items()))
        response = conn.getresponse()
        response.url = req.full_url
        # Match urllib's do_open contract for its HTTP error processor.
        response.msg = response.reason  # type: ignore[assignment]
        return response

    def finish(self, reusable: bool) -> None:
        if self.connection is not None:
            if reusable and self.pool:
                self.pool.release(self.route, self.connection)
            else:
                self.connection.close()
            self.connection = None
