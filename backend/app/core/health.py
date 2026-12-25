"""A tiny health endpoint for worker processes. A Cloud Run service must answer on $PORT; workers and the
scheduler have no web server, so they start this one when PORT is set. Compose and worker pools set no PORT."""
from __future__ import annotations

import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("health")


def serve_if_port(role: str = "worker") -> None:
    port = os.getenv("PORT")
    if not port:
        return
    body = ('{"status":"ok","role":"%s"}' % role).encode()

    class Ok(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass
    srv = ThreadingHTTPServer(("0.0.0.0", int(port)), Ok)
    threading.Thread(target=srv.serve_forever, daemon=True, name="health").start()
    log.info("%s health check on port %s", role, port)
