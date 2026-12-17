#!/usr/bin/env python3
"""Lightweight managed target HTTP server for AutoHeal lab & fault-injection testing."""

import argparse
import http.server
import json
import os
import socketserver

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class TargetHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def do_GET(self):
        if self.path == "/health":
            payload = json.dumps({"status": "ok", "service": "autoheal-target-web"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def log_message(self, format, *args):
        # Write concise access logs
        super().log_message(format, *args)


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def main():
    parser = argparse.ArgumentParser(description="AutoHeal Target Web Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()

    with ReusableTCPServer((args.host, args.port), TargetHandler) as httpd:
        print(f"AutoHeal Target Web Server listening on http://{args.host}:{args.port}", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
