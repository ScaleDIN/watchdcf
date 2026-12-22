#!/usr/bin/env python3
"""
webui - control watchdcf from a web page on this computer.

    python webui.py                 # opens http://127.0.0.1:8768/
    python webui.py --phone         # also let a phone on the same WiFi open it
    python webui.py --no-browser --port 9000

Without --phone the page is served to this computer only. The signal is generated here, by the same code
as the command line, so closing the page doesn't stop it: press Stop, or Ctrl+C here.
"""
import argparse
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import watchdcf as w

UI = Path(__file__).resolve().parent / "ui"
RATES = (192000, 96000)


class UserError(Exception):
    """A problem to show on the page."""


def build_page(web=False):
    """The page. web=True: the browser-only version, which makes the signal itself (build_site.py)."""
    body, css, js = ((UI / f).read_text("utf-8") for f in ("body.html", "device.css", "device.js"))
    base, core = ((UI / "kit" / f).read_text("utf-8") for f in ("base.css", "core.js"))
    extra = "".join(f'<script id="js-{i}"{t}>{(UI / "web" / f).read_text("utf-8")}</script>\n' for i, f, t in (
        ("code", "protocol.js", ""), ("worklet", "worklet.js", ' type="text/plain"'),
        ("backend", "backend.js", ""))) if web else ""
    cls = ' class="web"' if web else ""
    return (f'<!doctype html>\n<html lang="en"{cls}><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="description" content="Set a radio-controlled watch from your sound card">'
            '<link rel="icon" href="data:,"><title>WatchDCF</title>'
            f"<style>{base}\n{css}</style></head><body>\n{body}\n"
            f"<script>{core}</script>\n{extra}<script>{js}</script>\n</body></html>\n")


def lan_addresses():
    """This computer's local-network IPv4 addresses, the one used for outgoing traffic first."""
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))              # picks a route; sends nothing
            found.append(s.getsockname()[0])
        except OSError:
            pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [a for a in dict.fromkeys(found)
            # not is_global: also covers 100.64.0.0/10, which some shared WiFi networks use
            if not ipaddress.ip_address(a).is_global and not a.startswith(("127.", "169.254."))]


def parse_offset(text):
    if text in (None, "", "auto"):
        return None
    try:
        v = float(text)
    except ValueError:
        raise UserError("The UTC offset must be a number of hours.") from None
    if not -12 <= v <= 15:
        raise UserError("The UTC offset must be between -12 and +15 hours.")
    return v


class App:
    def __init__(self, ntp):
        # Every PortAudio call runs on this one thread: WASAPI (COM) is tied to the thread that
        # initialised it, while HTTP requests each arrive on a new one.
        self.audio = ThreadPoolExecutor(1, thread_name_prefix="audio")
        self.lock = threading.Lock()                 # guards the encoder's offset + state below
        self.clock = None
        self.player, self.now_playing, self.error = None, None, ""
        threading.Thread(target=self._get_time, args=(ntp,), daemon=True).start()

    def _get_time(self, ntp):
        self.clock = w.NtpClock(ntp)

    # ---- on the audio thread ----
    def _devices(self, rescan):
        import sounddevice as sd
        if rescan and not self.player:               # PortAudio lists devices only at start-up
            sd._terminate()
            sd._initialize()
        apis = [a["name"] for a in sd.query_hostapis()]

        def ok(i, rate, extra=None):
            try:
                sd.check_output_settings(device=i, samplerate=rate, channels=2,
                                         dtype="float32", extra_settings=extra)
                return True
            except Exception:                        # any refusal means "not this format"
                return False

        out = []
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] < 2:
                continue
            api = apis[d["hostapi"]]
            wasapi = "WASAPI" in api
            extra = sd.WasapiSettings(exclusive=True) if wasapi else None
            out.append({"id": i, "name": " ".join(d["name"].split()), "api": api,
                        "wasapi": wasapi,
                        # MME and DirectSound accept any rate but resample it to the mixer's
                        "mixer": api in ("MME", "Windows DirectSound"),
                        "rates": [r for r in RATES if ok(i, r)],
                        "exclusive": [r for r in RATES if wasapi and ok(i, r, extra)]})
        return out

    def _start(self, proto, device, exclusive, rate, volume, bridged, offset):
        self._stop()
        with self.lock:
            w.set_offset(offset)
        player = None
        try:
            gen = w.Generator(proto, rate, volume=volume, bridged=bridged)
            player = w.Player(gen, self.clock, device, exclusive)
            player.start()
        except Exception as e:
            if player:
                player.close()
            raise UserError(f"The sound device refused to start: {e}") from e
        self.now_playing = {"protocol": proto, "rate": rate, "offset": offset}
        self.player, self.error = player, ""

    def _stop(self):
        p, self.player, self.now_playing = self.player, None, None
        if p:
            p.close()

    # ---- called by HTTP requests ----
    def devices(self, rescan=False):
        return self.audio.submit(self._devices, rescan).result()

    def start(self, f):
        proto = f.get("protocol")
        if proto not in w.PROTOCOLS:
            raise UserError("Choose a station first.")
        if self.clock is None:
            raise UserError("Still getting the time from the internet. Try again in a moment.")
        try:
            device = int(f["device"])
            rate, volume = int(f.get("rate", RATES[0])), float(f.get("volume", 90)) / 100
        except (KeyError, ValueError):
            raise UserError("Choose a sound output first.") from None
        if rate not in RATES:
            raise UserError("Unsupported sample rate.")
        if rate <= 2 * w.PROTOCOLS[proto][0]:
            raise UserError(f"{rate // 1000} kHz is too low for this station: use 192 kHz.")
        if not 0 < volume <= 1:
            raise UserError("The level must be between 1 and 100 %.")
        self.audio.submit(self._start, proto, device, f.get("exclusive") == "1", rate, volume,
                          f.get("bridged") == "1", parse_offset(f.get("offset"))).result()

    def stop(self):
        self.audio.submit(self._stop).result()
        self.error = ""

    def status(self, q):
        """State, plus the minute being sent (or a preview of the station chosen on the page)."""
        player, playing = self.player, self.now_playing
        if player and playing and not player.active:
            self.stop()
            self.error = "The sound device stopped. Was it unplugged or taken by another program?"
            player = playing = None
        s = {"running": bool(player and playing), "playing": playing, "error": self.error,
             "note": player.note if player else "", "ready": self.clock is not None}
        if not s["ready"]:
            return s
        now = self.clock.now()
        s.update(now=now, ntp=self.clock.info, pc_off_ms=round(1000 * (now - time.time())))
        proto = playing["protocol"] if playing else q.get("protocol")
        if proto in w.PROTOCOLS:
            m0 = int(now) // 60 * 60
            with self.lock:
                if not playing:
                    offset = parse_offset(q.get("offset"))
                    if offset != w.OFFSET_H:
                        w.set_offset(offset)
                s.update(protocol=proto, m0=m0, frame=w.frame_tenths(proto, m0),
                         station_offset=w.station_offset(proto, now))
        return s


class Handler(BaseHTTPRequestHandler):
    app = None
    key = ""                                         # phone mode: the secret in the link
    addresses = []                                   # phone mode: our addresses on the network

    def _send(self, code, body, ctype="application/json", headers=()):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        for h in headers:
            self.send_header(*h)
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self):
        """Only our own page may use this: refuse other sites (CSRF, DNS rebinding), and
        other devices that didn't open the phone link."""
        port = self.server.server_address[1]
        hosts = {f"{a}:{port}" for a in ("127.0.0.1", "localhost", *self.addresses)}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and (
                origin is None or origin in {"http://" + h for h in hosts}):
            if self._is_local() or self._has_key():
                return True
        self._send(403, "Open the phone link shown on the computer.", "text/plain")
        return False

    def _is_local(self):
        return self.client_address[0] == "127.0.0.1"

    def _has_key(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", "")).get("watchdcf")
        except CookieError:
            return False
        return bool(self.key and c and secrets.compare_digest(c.value.encode(), self.key.encode()))

    def _status(self, q):
        s = self.app.status(q)
        if self._is_local() and self.key:            # only this computer gets to see the link
            port = self.server.server_address[1]
            s["phone"] = [f"http://{a}:{port}/{self.key}" for a in self.addresses]
        return s

    def _run(self, fn):
        try:
            self._send(200, fn())
        except UserError as e:
            self._send(400, {"error": str(e)})

    def do_GET(self):
        if self.key and secrets.compare_digest(self.path.encode(), b"/" + self.key.encode()):
            return self._send(303, "", "text/plain", [("Location", "/"), (
                "Set-Cookie", f"watchdcf={self.key}; Path=/; HttpOnly; SameSite=Lax")])
        if not self._allowed():
            return
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            self._send(200, build_page(), "text/html")
        elif u.path == "/status.json":
            self._run(lambda: self._status(q))
        elif u.path == "/devices.json":
            self._run(lambda: self.app.devices("rescan" in q))
        else:
            self._send(404, {"error": "Not found"})

    def do_POST(self):
        if not self._allowed():
            return
        size = self.headers.get("Content-Length", "0")
        if not re.fullmatch(r"\d{1,4}", size):
            return self._send(400, {"error": "Bad request"})
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(int(size)).decode("utf-8", "replace")).items()}
        action = {"/start": lambda: self.app.start(f), "/stop": self.app.stop}.get(self.path)
        if not action:
            return self._send(404, {"error": "Not found"})
        self._run(lambda: action() or {"ok": True})

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False      # on Windows, reuse would let two copies share the port


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8768)
    ap.add_argument("--phone", action="store_true",
                    help="let phones on the same network open the page, with a private link")
    ap.add_argument("--no-browser", action="store_true", help="don't open the page")
    ap.add_argument("--ntp", nargs="+", default=["pool.ntp.org", "time.google.com",
                                                 "time.cloudflare.com"])
    a = ap.parse_args()
    url = f"http://127.0.0.1:{a.port}/"
    try:
        server = Server(("0.0.0.0" if a.phone else "127.0.0.1", a.port), Handler)
    except OSError as e:
        ap.exit(1, f"Can't use port {a.port} ({e.strerror}). Is WatchDCF already running? "
                   f"Open {url} or choose another --port.\n")
    Handler.app = app = App(a.ntp)
    print(f"WatchDCF is at {url}  (Ctrl+C to quit)", flush=True)
    if a.phone:
        Handler.addresses = lan_addresses()
        # no look-alike characters: people type this on a phone
        Handler.key = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
        for addr in Handler.addresses:
            print(f"On your phone:  http://{addr}:{a.port}/{Handler.key}", flush=True)
        if not Handler.addresses:
            print("No network address found: connect this computer to your WiFi or router.")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        app.stop()


if __name__ == "__main__":
    main()
