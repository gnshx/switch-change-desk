import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/health", "/version"):
            self.send_error(404)
            return
        version = os.environ.get("APP_VERSION", "v1.0.0")
        healthy = version != "v9.9.9"
        self.send_response(200 if self.path == "/version" or healthy else 503)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"version": version, "healthy": healthy}).encode())


HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
