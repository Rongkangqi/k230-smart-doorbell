"""Private TLS API. No listener until USB provisioning is complete."""

import hmac
import json
import logging
import os
import queue
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .audio import PACKET
from .core import Device

CONFIG = Path("/etc/doorbell")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    slots = threading.BoundedSemaphore(12)

    def process_request(self, request, address):
        if self.slots.acquire(False):
            super().process_request(request, address)
        else:
            request.close()

    def process_request_thread(self, request, address):
        try:
            request.settimeout(6)
            with self.tls.wrap_socket(request, server_side=True) as sock:
                super().process_request_thread(sock, address)
        except OSError:
            request.close()
        finally:
            self.slots.release()

    def handle_error(self, request, address):
        import sys

        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, address)


class API(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, body=None, status=200):
        binary = isinstance(body, bytes)
        if not binary:
            body = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header(
            "Content-Type", "application/octet-stream" if binary else "application/json"
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, post):
        if not hmac.compare_digest(
            self.headers.get("Authorization", "").encode(), self.server.auth
        ):
            self.close_connection = True
            return self.reply(None, 401)
        dev = self.server.device
        route = self.path
        try:
            size = int(self.headers.get("Content-Length", 0))
            if (
                size < 0
                or size > 8192
                or self.headers.get("Transfer-Encoding")
                or (not post and size)
            ):
                self.close_connection = True
                return self.reply(None, 413)
            if post:
                data = self.rfile.read(size)
                if route == "/speak":
                    if len(data) != PACKET or dev.settings["privacy"]:
                        return self.reply(None, 409)
                    dev.audio.play(data)
                    return self.reply(True)
                args = json.loads(data)
                if route == "/ring":
                    return self.reply(
                        dev.ring(
                            "test", silent=isinstance(args, dict) and args.get("silent") is True
                        )
                    )
                if route == "/configure":
                    dev.configure(args)
                elif route == "/sync":
                    dev.offset = int(args["epoch"]) - time.monotonic()
                elif route == "/ack":
                    dev.store.ack(args["id"])
                elif route == "/erase":
                    dev.store.erase(args["id"])
                elif route in ("/enroll", "/forget"):
                    name = args["name"]
                    if (
                        not isinstance(name, str)
                        or not name.isprintable()
                        or not 1 <= len(name.strip()) <= 24
                    ):
                        raise ValueError()
                    if route == "/forget":
                        dev.store.change_face(name)
                    else:
                        result = queue.Queue(1)
                        dev.actions.put_nowait((name, result))
                        if not result.get(timeout=6):
                            return self.reply(None, 409)
                else:
                    return self.reply(None, 404)
                return self.reply(True)
            if route == "/state":
                return self.reply({"device": dev.status(), "events": dev.store.pending()})
            if route == "/live":
                with dev.lock:
                    frame = dev.frame
                return self.reply(frame or b"")
            if route.startswith(("/photo/", "/clip/")):
                data = dev.store.read(route.split("/")[-1], route.startswith("/clip/"))
                return self.reply(data, 404 if data is None else 200)
            if route == "/listen":
                if dev.settings["privacy"] or not dev.mic.acquire(False):
                    return self.reply(None, 409)
                try:
                    self.close_connection = True
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    for packet in dev.audio.listen():
                        if dev.settings["privacy"]:
                            break
                        self.wfile.write(packet)
                finally:
                    dev.mic.release()
                return
            self.reply(None, 404)
        except (ValueError, TypeError, KeyError, queue.Empty, queue.Full):
            self.reply(None, 400)


def network(dev):
    """The bell and recorder stay up even if the interface is absent at boot."""
    delay = 1
    while True:
        try:
            cfg = json.loads((CONFIG / "config.json").read_text())
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.minimum_version = ssl.TLSVersion.TLSv1_2
            tls.load_cert_chain(CONFIG / "cert.pem", CONFIG / "private.pem")
            with Server((cfg["bind"], 18785), API) as server:
                server.device = dev
                server.auth = ("Bearer " + cfg["secret"]).encode()
                server.tls = tls
                server.serve_forever()
        except (ValueError, KeyError, OSError) as exc:
            if delay == 1:
                logging.getLogger(__name__).warning("Network unavailable (%s)", type(exc).__name__)
            time.sleep(delay)
            delay = min(30, delay * 2)


def supervise(dev):
    threading.Thread(target=dev.keys, daemon=True).start()
    inputs = CONFIG / "inputs.json"
    if inputs.exists():
        for pin, signal in json.loads(inputs.read_text()).items():
            if pin in ("18", "29", "27") and signal in ("pir", "tamper"):
                trigger = "release" if signal == "pir" else "press"
                threading.Thread(target=dev.keys, args=(pin, signal, trigger), daemon=True).start()
    if (CONFIG / "config.json").exists():
        threading.Thread(target=network, args=(dev,), daemon=True).start()

    def watchdog():
        while True:
            time.sleep(5)
            if time.monotonic() - dev.deadline > 30:
                os._exit(70)

    threading.Thread(target=watchdog, daemon=True).start()
    dev.run()


if __name__ == "__main__":
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    supervise(Device(os.environ.get("BELL_DATA", "/data/doorbell")))
