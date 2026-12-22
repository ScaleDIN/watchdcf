"""Run from the project folder:  python -m unittest discover tests"""
import datetime as dt
import http.client
import random
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import watchdcf as w
import webui

FS = 192000


def ts(*a):
    return int(dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp())


UK_CHANGES = ts(2026, 3, 29, 1), ts(2026, 10, 25, 1)
MINUTES = ([ts(2026, 1, 1) - 60, ts(2026, 1, 1), ts(2028, 2, 29, 15, 59), ts(2026, 1, 1, 4)]
           + [c + 60 * k for c in UK_CHANGES for k in (-62, -61, -60, -2, -1, 0)]
           + [ts(2026, 1, 1) + 60 * random.Random(1).randrange(525600 * 8) for _ in range(300)])


def bcd(bits, weights):
    return sum(b * v for b, v in zip(bits, weights, strict=True))


def decode_msf(high):
    off = 1 - np.array([[int(c) for c in s] for s in high])
    assert off[0].tolist() == [1] * 5 + [0] * 5
    assert off[1:, 0].all() and not off[1:, 3:].any()
    a, b = off[:, 1], off[:, 2]
    assert a[52:60].tolist() == [0, 1, 1, 1, 1, 1, 1, 0]
    for lo, hi, p in ((17, 25, 54), (25, 36, 55), (36, 39, 56), (39, 52, 57)):
        assert (a[lo:hi].sum() + b[p]) % 2 == 1
    t = dt.datetime(2000 + bcd(a[17:25], [80, 40, 20, 10, 8, 4, 2, 1]),
                    bcd(a[25:30], [10, 8, 4, 2, 1]), bcd(a[30:36], [20, 10, 8, 4, 2, 1]),
                    bcd(a[39:45], [20, 10, 8, 4, 2, 1]), bcd(a[45:52], [40, 20, 10, 8, 4, 2, 1]))
    assert bcd(a[36:39], [4, 2, 1]) == t.isoweekday() % 7
    return t, bool(b[58]), bool(b[53])


def decode_bpc(high):
    n = [s.count("0") for s in high]
    assert all(s == "0" * k + "1" * (10 - k) for s, k in zip(high, n))
    out = []
    for block in range(3):
        q = n[20 * block:20 * block + 20]
        assert q[0] == 0 and min(q[1:]) >= 1
        bits = "".join(f"{v - 1:02b}" for v in q[1:])

        def field(first, last):
            return int(bits[2 * first - 2:2 * last], 2)
        assert bits[:18].count("1") % 2 == int(bits[19])
        assert bits[20:36].count("1") % 2 == int(bits[37])
        t = dt.datetime(2000 + 64 * int(bits[36]) + field(16, 18), field(14, 15), field(11, 13),
                        field(3, 4) + 12 * int(bits[18]), field(5, 7), 20 * field(1, 1))
        assert field(8, 9) == t.isoweekday()
        out.append(t)
    return out


def local(proto, t):
    return dt.datetime.fromtimestamp(t + w.station_offset(proto, t), dt.timezone.utc).replace(tzinfo=None)


class Protocols(unittest.TestCase):
    def setUp(self):
        w.set_offset(None)

    def test_msf(self):
        for m in MINUTES:
            t, dst, warning = decode_msf(w.frame_tenths("msf", m))
            self.assertEqual(t, local("msf", m + 60))
            self.assertEqual(dst, w.eu_dst(m + 60))
            if m < ts(2027, 1, 1) and any(abs(m - c) < 7200 for c in UK_CHANGES):
                self.assertEqual(warning, any(-61 * 60 <= m - c <= -60 for c in UK_CHANGES))

    def test_bpc(self):
        for m in MINUTES:
            for i, t in enumerate(decode_bpc(w.frame_tenths("bpc", m))):
                self.assertEqual(t, local("bpc", m + 20 * i))

    def test_bpc_off_air_recording(self):
        # Symbols of a recording quoted on Wikipedia's BPC page: 07:34:00 on a Sunday
        n = [s.count("0") - 1 for s in w.frame_tenths("bpc", ts(2014, 12, 27, 23, 34))[1:11]]
        self.assertEqual(n, [0, 0, 1, 3, 2, 0, 2, 1, 3, 0])

    def test_wwvb_dst_bits(self):
        for day, want in {(3, 7): "00", (3, 8): "10", (3, 9): "11",
                          (10, 31): "11", (11, 1): "01", (11, 2): "00"}.items():
            f = w.wwvb_frame(ts(2026, *day, 12))
            self.assertEqual("".join("01"[int(x > 0.3)] for x in f[57:59]), want)

    def test_offset(self):
        w.frame_tenths("msf", ts(2026, 7, 1))            # must not survive in the cache
        w.set_offset(8)
        t, dst, _ = decode_msf(w.frame_tenths("msf", ts(2026, 7, 1)))
        self.assertEqual((t, dst), (dt.datetime(2026, 7, 1, 8, 1), False))

    def test_wwvb_offset(self):
        """A watch on Denver standard time must show the requested local time."""
        def field(f, i, weights):
            return sum(v for k, v in enumerate(weights) if abs(f[i + k] - 0.5) < 0.01)
        for hours in (8, -3.5, 5.75):
            w.set_offset(hours)
            for m in (ts(2026, 7, 1, 22, 40), ts(2026, 12, 31, 23, 50)):
                f = w.wwvb_frame(m)
                utc = (dt.datetime(2000 + field(f, 45, [80, 40, 20, 10]) + field(f, 50, [8, 4, 2, 1]), 1, 1)
                       + dt.timedelta(days=field(f, 22, [200, 100]) + field(f, 25, [80, 40, 20, 10])
                                      + field(f, 30, [8, 4, 2, 1]) - 1,
                                      hours=field(f, 12, [20, 10]) + field(f, 15, [8, 4, 2, 1]),
                                      minutes=field(f, 1, [40, 20, 10]) + field(f, 5, [8, 4, 2, 1])))
                self.assertEqual(utc - dt.timedelta(hours=7), local("wwvb", m))
                self.assertEqual(local("wwvb", m), dt.datetime.fromtimestamp(m, dt.timezone.utc)
                                 .replace(tzinfo=None) + dt.timedelta(hours=hours))
                self.assertTrue(max(f[57:59]) < 0.3)

    def test_waveform_matches_frame(self):
        """Demodulate the rendered audio of every protocol."""
        n = FS // 10
        mid = slice(n // 5, 4 * n // 5)
        for proto, (carrier, _, _, reduced) in w.PROTOCOLS.items():
            g = w.Generator(proto, FS)
            lo = np.exp(-2j * np.pi * carrier * np.arange(n) / FS)[mid]
            m = ts(2026, 6, 1, 12, 34)
            want = "".join(w.frame_tenths(proto, m))[:200]
            for i, c in enumerate(want):
                level = 2 * abs(np.mean(g.render(m + i / 10, n)[mid, 0] * lo)) / g.volume
                self.assertAlmostEqual(level, 1.0 if c == "1" else reduced, delta=0.02)


class Addresses(unittest.TestCase):
    def test_shared_wifi_addresses_are_offered(self):
        found = ["100.118.1.2", "192.168.1.5", "169.254.3.4", "127.0.0.1", "8.8.8.8"]
        with mock.patch("socket.gethostbyname_ex", return_value=("pc", [], found)), \
                mock.patch("socket.socket.connect", side_effect=OSError):
            self.assertEqual(webui.lan_addresses(), ["100.118.1.2", "192.168.1.5"])


class WebAccess(unittest.TestCase):
    """No sound device needed: only checks who may talk to the server."""

    def setUp(self):
        class FakeApp:
            stopped = 0

            def status(self, q):
                return {"running": False}

            def stop(self):
                self.stopped += 1

        class H(webui.Handler):
            app = FakeApp()
            key = "secret22"
            local = True

            def _is_local(self):
                return self.local
        self.H = H
        self.server = webui.Server(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def ask(self, method, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, headers=headers)
        r = c.getresponse()
        body = r.read().decode()
        c.close()
        return r, body

    def test_this_computer(self):
        r, body = self.ask("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertIn("WatchDCF", body)
        self.assertEqual(self.ask("POST", "/stop")[0].status, 200)

    def test_other_sites_refused(self):
        self.assertEqual(self.ask("POST", "/stop", Origin="http://evil.example")[0].status, 403)
        self.assertEqual(self.ask("GET", "/status.json", Host="evil.example")[0].status, 403)
        self.assertEqual(self.H.app.stopped, 0)

    def test_phone_needs_the_link(self):
        self.H.local = False
        for headers in ({}, {"Cookie": "watchdcf=wrong"}):
            self.assertEqual(self.ask("GET", "/", **headers)[0].status, 403)
            self.assertEqual(self.ask("POST", "/stop", **headers)[0].status, 403)
        self.assertEqual(self.ask("GET", "/wrong")[0].status, 403)
        r, _ = self.ask("GET", "/secret22")
        self.assertEqual((r.status, r.getheader("Location")), (303, "/"))
        cookie = r.getheader("Set-Cookie").split(";")[0]
        r, body = self.ask("GET", "/status.json", Cookie=cookie)
        self.assertEqual(r.status, 200)
        self.assertNotIn("secret22", body)
        self.assertEqual(self.ask("POST", "/stop", Cookie=cookie)[0].status, 200)


if __name__ == "__main__":
    unittest.main()
