#!/usr/bin/env python3
"""
watchdcf - fake a longwave time-signal transmitter with your sound card.

Time is taken from NTP (not the Windows clock), encoded as DCF77 / MSF /
WWVB / JJY / BPC and played as an amplitude-modulated 40-77.5 kHz carrier. Feed the
output into a loop of wire next to a radio-controlled watch and trigger a manual reception.

Needs a sound card / DAC that really outputs 192 kHz (or 96 kHz for JJY-40).
Usage examples:
    python webui.py                                           # the web page
    python watchdcf.py --list-devices
    python watchdcf.py dcf77 --device 12 --exclusive
    python watchdcf.py wwvb  --bridged
    python watchdcf.py jjy60 --wav test.wav --seconds 300     # no audio, write file

Protocol to use for the watch's home time zone:
    +0, +1, +2       msf (Anthorn, 60 kHz) or dcf77 (Mainflingen, 77.5 kHz)
    +8               bpc (Shangqiu, 68.5 kHz)
    +9               jjy40 (Fukushima) or jjy60 (Fukuoka/Saga)
    -8, -7, -6, -5   wwvb (Fort Collins, 60 kHz)
"""
import argparse
import calendar
import datetime as dt
import socket
import struct
import sys
import threading
import time
from functools import lru_cache

import numpy as np

UTC = dt.timezone.utc
OFFSET_H = None  # --offset override: encode local time at this UTC offset, no DST


# --------------------------------------------------------------------------- #
# NTP (minimal SNTP client; result is anchored to perf_counter, not system clock)
# --------------------------------------------------------------------------- #
NTP_EPOCH_OFFSET = 2208988800  # 1900 -> 1970


def sntp_query(server, timeout=2.0):
    """Return (unix_time_at_reply_arrival, perf_counter_at_reply, delay)."""
    pkt = b"\x1b" + 47 * b"\0"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.connect((server, 123))
        pc1 = time.perf_counter()
        s.send(pkt)
        data = s.recv(48)
        pc4 = time.perf_counter()
    if len(data) < 48:
        raise OSError("short NTP reply")
    f = struct.unpack("!12I", data[:48])
    t2 = f[8] - NTP_EPOCH_OFFSET + f[9] / 2**32
    t3 = f[10] - NTP_EPOCH_OFFSET + f[11] / 2**32
    delay = (pc4 - pc1) - (t3 - t2)
    return t3 + delay / 2, pc4, delay


class NtpClock:
    """UTC clock = NTP anchor + perf_counter. Resyncs in a background thread."""

    def __init__(self, servers, resync_s=900, log=print):
        self.servers, self.resync_s, self.log = servers, resync_s, log
        self.anchor = None  # (unix, perf_counter)
        self.info = ""
        self.sync()
        threading.Thread(target=self._loop, daemon=True).start()

    def sync(self):
        best = None
        for srv in self.servers:
            for _ in range(4):
                try:
                    r = sntp_query(srv)
                except OSError:
                    continue
                if best is None or r[2] < best[2]:
                    best = r + (srv,)
        if best is None:
            if self.anchor is None:
                self.log("WARNING: no NTP reply, falling back to the system clock")
                self.anchor = (time.time(), time.perf_counter())
            else:
                self.log("NTP resync failed, keeping previous anchor")
            return
        unix, pc, delay, srv = best
        old = self.now(pc) if self.anchor else None
        self.anchor = (unix, pc)
        self.info = f"{srv} (delay {delay*1000:.0f} ms)"
        if old is not None:
            self.log(f"NTP resync: step {1000*(unix-old):+.1f} ms via {self.info}")
        else:
            self.log(f"NTP: {self.info}; system clock is off by "
                     f"{1000*(unix-time.time()):+.0f} ms")

    def _loop(self):
        while True:
            time.sleep(self.resync_s)
            self.sync()

    def now(self, pc=None):
        u, p = self.anchor
        return u + ((time.perf_counter() if pc is None else pc) - p)


# --------------------------------------------------------------------------- #
# Calendar helpers (hand-rolled DST rules so no tzdata is needed on Windows)
# --------------------------------------------------------------------------- #
def _nth_sunday(year, month, n):
    """n-th Sunday of month; n=-1 for the last one. Returns a date."""
    days = [d for d in calendar.Calendar().itermonthdates(year, month)
            if d.month == month and d.weekday() == 6]
    return days[n]


def _utc(y, mo, d, h):
    return dt.datetime(y, mo, d, h, tzinfo=UTC).timestamp()


def eu_dst(epoch):
    """European (CEST / BST) summer time in effect? (01:00 UTC, last Sun Mar..Oct)"""
    y = dt.datetime.fromtimestamp(epoch, UTC).year
    a, b = _nth_sunday(y, 3, -1), _nth_sunday(y, 10, -1)
    return _utc(y, 3, a.day, 1) <= epoch < _utc(y, 10, b.day, 1)


def us_dst(epoch):
    """US (Mountain) DST in effect? 2nd Sun Mar 09:00Z .. 1st Sun Nov 08:00Z"""
    y = dt.datetime.fromtimestamp(epoch, UTC).year
    a, b = _nth_sunday(y, 3, 1), _nth_sunday(y, 11, 0)
    return _utc(y, 3, a.day, 9) <= epoch < _utc(y, 11, b.day, 8)


def enc(value, weights):
    """Greedy BCD-style encode; `weights` in transmission order."""
    out = [0] * len(weights)
    for i in sorted(range(len(weights)), key=lambda i: -weights[i]):
        if value >= weights[i]:
            out[i] = 1
            value -= weights[i]
    return out


def put(bits, start, value, weights):
    bits[start:start + len(weights)] = enc(value, weights)


# --------------------------------------------------------------------------- #
# Protocols. frame(minute_epoch) -> 60 edge times (s), one per second.
#   low_first=True : carrier is reduced during [0, edge) of each second
#   low_first=False: carrier is full during [0, edge), reduced afterwards
# A 60 x k array gives k edges per second; the carrier toggles at each one
# (unused edges = 1.0, i.e. never reached).
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=8)
def dcf77_frame(m0):
    """Frame that starts at m0 carries the time of the NEXT minute (m0+60), CET/CEST."""
    e = m0 + 60
    dst = eu_dst(e) if OFFSET_H is None else False
    off = (7200 if dst else 3600) if OFFSET_H is None else int(OFFSET_H * 3600)
    local = dt.datetime.fromtimestamp(e + off, UTC)
    b = [0] * 60
    b[16] = int(OFFSET_H is None and eu_dst(e) != eu_dst(e + 3600))       # DST change announcement
    b[17], b[18] = int(dst), int(not dst)            # Z1 (CEST), Z2 (CET)
    b[20] = 1                                        # start of time information
    put(b, 21, local.minute, [1, 2, 4, 8, 10, 20, 40])
    b[28] = sum(b[21:28]) & 1
    put(b, 29, local.hour, [1, 2, 4, 8, 10, 20])
    b[35] = sum(b[29:35]) & 1
    put(b, 36, local.day, [1, 2, 4, 8, 10, 20])
    put(b, 42, local.isoweekday(), [1, 2, 4])
    put(b, 45, local.month, [1, 2, 4, 8, 10])
    put(b, 50, local.year % 100, [1, 2, 4, 8, 10, 20, 40, 80])
    b[58] = sum(b[36:58]) & 1
    edge = np.array([0.2 if x else 0.1 for x in b])
    edge[59] = 0.0                                   # no reduction: minute marker
    return edge


@lru_cache(maxsize=8)
def msf_frame(m0):
    """MSF (60 kHz). Frame that starts at m0 carries the NEXT minute (m0+60), GMT/BST.

    Every second starts with 100 ms carrier off, then bit A (100-200 ms) and
    bit B (200-300 ms), where 1 = carrier off."""
    e = m0 + 60
    dst = eu_dst(e) if OFFSET_H is None else False
    off = (3600 if dst else 0) if OFFSET_H is None else int(OFFSET_H * 3600)
    t = dt.datetime.fromtimestamp(e + off, UTC)
    a, b = [0] * 60, [0] * 60                        # b[1..16] = DUT1, sent as 0.0 s
    put(a, 17, t.year % 100, [80, 40, 20, 10, 8, 4, 2, 1])
    put(a, 25, t.month, [10, 8, 4, 2, 1])
    put(a, 30, t.day, [20, 10, 8, 4, 2, 1])
    put(a, 36, t.isoweekday() % 7, [4, 2, 1])        # Sunday = 0
    put(a, 39, t.hour, [20, 10, 8, 4, 2, 1])
    put(a, 45, t.minute, [40, 20, 10, 8, 4, 2, 1])
    a[53:59] = [1] * 6                               # 52-59 = 01111110, end of minute
    # summer time change coming up: set in the 61 minutes before it
    b[53] = int(OFFSET_H is None and eu_dst(m0) != eu_dst(m0 + 61 * 60))
    b[54] = 1 - (sum(a[17:25]) & 1)                  # odd parity: year
    b[55] = 1 - (sum(a[25:36]) & 1)                  # month + day
    b[56] = 1 - (sum(a[36:39]) & 1)                  # day of week
    b[57] = 1 - (sum(a[39:52]) & 1)                  # hour + minute
    b[58] = int(dst)
    edges = {(0, 0): (0.1, 1.0, 1.0), (1, 0): (0.2, 1.0, 1.0),
             (0, 1): (0.1, 0.2, 0.3), (1, 1): (0.3, 1.0, 1.0)}
    edge = np.array([edges[ab] for ab in zip(a, b)])
    edge[0] = (0.5, 1.0, 1.0)                        # minute marker
    return edge


@lru_cache(maxsize=8)
def bpc_frame(m0):
    """BPC (68.5 kHz), China Standard Time = UTC+8. Three 20 s blocks per minute, each
    carrying the time at which that block starts. Two bits per second, plain binary."""
    t = dt.datetime.fromtimestamp(m0 + int((8 if OFFSET_H is None else OFFSET_H) * 3600), UTC)
    year = t.year % 100
    edge = []
    for block in range(3):
        q = [0] * 20                                 # symbols 0..3, one per second
        q[1] = block                                 # second 00 / 20 / 40
        q[3], q[4] = divmod(t.hour % 12, 4)
        q[5], q[6], q[7] = t.minute >> 4, t.minute >> 2 & 3, t.minute & 3
        q[8], q[9] = divmod(t.isoweekday(), 4)       # Monday = 1 .. Sunday = 7
        q[10] = 2 * (t.hour >= 12) + (sum(x.bit_count() for x in q[1:10]) & 1)
        q[11], q[12], q[13] = t.day >> 4, t.day >> 2 & 3, t.day & 3
        q[14], q[15] = divmod(t.month, 4)
        q[16], q[17], q[18] = year >> 4 & 3, year >> 2 & 3, year & 3
        q[19] = 2 * (year >> 6) + (sum(x.bit_count() for x in q[11:19]) & 1)
        edge += [0.0] + [0.1 * (x + 1) for x in q[1:]]   # no reduction: block marker
    return np.array(edge)


@lru_cache(maxsize=8)
def wwvb_frame(m0):
    """Amplitude-keyed WWVB (60 kHz, UTC). Frame start time = the minute it starts.

    WWVB carries UTC and the watch subtracts its home zone. With --offset, the UTC sent is
    shifted so that a watch on Denver time (UTC-7, DST off) shows the wanted local time."""
    t = dt.datetime.fromtimestamp(m0 + (0 if OFFSET_H is None else int((OFFSET_H + 7) * 3600)), UTC)
    doy = t.timetuple().tm_yday
    b = [0] * 60
    put(b, 1, (t.minute // 10) * 10, [40, 20, 10])
    put(b, 5, t.minute % 10, [8, 4, 2, 1])
    put(b, 12, (t.hour // 10) * 10, [20, 10])
    put(b, 15, t.hour % 10, [8, 4, 2, 1])
    put(b, 22, (doy // 100) * 100, [200, 100])
    put(b, 25, (doy % 100) // 10 * 10, [80, 40, 20, 10])
    put(b, 30, doy % 10, [8, 4, 2, 1])
    b[36], b[37], b[38] = 1, 0, 1                    # UT1 correction positive, 0.0 s
    put(b, 45, (t.year % 100) // 10 * 10, [80, 40, 20, 10])
    put(b, 50, t.year % 10, [8, 4, 2, 1])
    b[55] = int(calendar.isleap(t.year))
    day0 = m0 - m0 % 86400
    # 57 = DST at the end of this UTC day, 58 = at its start: "10" begins, "01" ends today
    b[57], b[58] = int(us_dst(day0 + 86400)), int(us_dst(day0))
    if OFFSET_H is not None:
        b[57] = b[58] = 0
    edge = np.array([0.5 if x else 0.2 for x in b])
    for s in (0, 9, 19, 29, 39, 49, 59):
        edge[s] = 0.8
    return edge


@lru_cache(maxsize=8)
def jjy_frame(m0):
    """JJY (40/60 kHz), JST = UTC+9, time of the minute the frame starts."""
    t = dt.datetime.fromtimestamp(m0 + int((9 if OFFSET_H is None else OFFSET_H) * 3600), UTC)
    doy = t.timetuple().tm_yday
    b = [0] * 60
    put(b, 1, (t.minute // 10) * 10, [40, 20, 10])
    put(b, 5, t.minute % 10, [8, 4, 2, 1])
    put(b, 12, (t.hour // 10) * 10, [20, 10])
    put(b, 15, t.hour % 10, [8, 4, 2, 1])
    put(b, 22, (doy // 100) * 100, [200, 100])
    put(b, 25, (doy % 100) // 10 * 10, [80, 40, 20, 10])
    put(b, 30, doy % 10, [8, 4, 2, 1])
    b[36] = sum(b[12:19]) & 1                        # PA1: hour parity
    b[37] = sum(b[1:9]) & 1                          # PA2: minute parity
    put(b, 41, (t.year % 100) // 10 * 10, [80, 40, 20, 10])
    put(b, 45, t.year % 10, [8, 4, 2, 1])
    put(b, 50, (t.isoweekday() % 7), [4, 2, 1])      # Sunday = 0
    edge = np.array([0.5 if x else 0.8 for x in b])
    for s in (0, 9, 19, 29, 39, 49, 59):
        edge[s] = 0.2
    return edge


PROTOCOLS = {
    #  name    carrier Hz  frame fn     low_first  reduced level
    "dcf77": (77500, dcf77_frame, True, 0.15),
    "msf": (60000, msf_frame, True, 0.0),            # on-off keying
    "wwvb": (60000, wwvb_frame, True, 0.14),
    "jjy40": (40000, jjy_frame, False, 0.10),
    "jjy60": (60000, jjy_frame, False, 0.10),
    "bpc": (68500, bpc_frame, True, 0.316),          # -10 dB
}


def set_offset(hours):
    """Encode local time at this UTC offset (None = the station's own time)."""
    global OFFSET_H
    OFFSET_H = hours
    for fn in {p[1] for p in PROTOCOLS.values()}:    # cached frames used the old offset
        fn.cache_clear()


def station_offset(proto, epoch):
    """UTC offset in seconds of the time this protocol encodes at `epoch`."""
    if OFFSET_H is not None:
        return int(OFFSET_H * 3600)
    if proto == "wwvb":
        return 0
    if proto in ("dcf77", "msf"):
        return 3600 * ((proto == "dcf77") + eu_dst(epoch))
    return 3600 * (8 if proto == "bpc" else 9)


def frame_tenths(proto, m0):
    """The minute as 60 strings of 10 characters, one per 0.1 s: 1 = full carrier, 0 = reduced."""
    _, frame, low_first, _ = PROTOCOLS[proto]
    mid = np.arange(10) / 10 + 0.05
    toggled = (mid[None, :, None] >= frame(m0).reshape(60, 1, -1)).sum(axis=2) % 2 == 1
    high = toggled if low_first else ~toggled
    return ["".join("01"[int(v)] for v in sec) for sec in high]


# --------------------------------------------------------------------------- #
# Signal generator
# --------------------------------------------------------------------------- #
class Generator:
    def __init__(self, proto, fs, carrier=None, volume=0.9, bridged=False, ramp_ms=2.0):
        c, self.frame, self.low_first, self.reduced = PROTOCOLS[proto]
        self.carrier = carrier or c
        self.fs, self.volume, self.bridged = fs, volume, bridged
        self.phase = 0.0
        # Smooth the keying edges (Hann-shaped ramp of ~ramp_ms) instead of hard steps:
        # keeps the sidebands narrow, so the DAC's output filter and the loop don't ring.
        k = max(1, int(round(ramp_ms * 1e-3 * fs)) | 1)
        self.win = np.hanning(k + 2)[1:-1] if k > 1 else np.ones(1)
        self.win /= self.win.sum()

    def envelope(self, t):
        m = np.floor(t / 60.0).astype(np.int64)
        s = t - m * 60.0
        sec = np.clip(np.floor(s).astype(np.int64), 0, 59)
        frac = s - sec
        toggled = np.empty(t.shape, dtype=bool)
        for mv in np.unique(m):
            mask = m == mv
            edges = self.frame(int(mv) * 60).reshape(60, -1)[sec[mask]]
            toggled[mask] = (frac[mask, None] >= edges).sum(axis=1) % 2 == 1
        low = ~toggled if self.low_first else toggled
        return np.where(low, self.reduced, 1.0)

    def render(self, t0, n):
        """n stereo samples whose first sample is played at unix time t0."""
        h = len(self.win) // 2
        t = t0 + np.arange(-h, n + h) / self.fs
        env = np.convolve(self.envelope(t), self.win, mode="valid")   # n samples
        ph = self.phase + np.arange(1, n + 1) * (self.carrier / self.fs)
        self.phase = ph[-1] % 1.0
        x = (self.volume * np.sin(2 * np.pi * ph) * env).astype(np.float32)
        return np.stack([x, -x if self.bridged else x], axis=1)


# --------------------------------------------------------------------------- #
# Front ends
# --------------------------------------------------------------------------- #
def write_wav(gen, path, clock_t0, seconds):
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(gen.fs)
        blk = gen.fs // 10
        for i in range(seconds * 10):
            y = gen.render(clock_t0 + i / 10, blk)
            w.writeframes((y * 32767).astype("<i2").tobytes())
    print(f"wrote {path}: {seconds}s @ {gen.fs} Hz starting {fmt(clock_t0)} UTC")


def fmt(t):
    return dt.datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%d %H:%M:%S")


def list_devices():
    import sounddevice as sd
    apis = sd.query_hostapis()
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] >= 2:
            print(f"{i:3d}  {apis[d['hostapi']]['name']:<22} {d['name']}  "
                  f"(default {d['default_samplerate']:.0f} Hz)")


class Player:
    """Plays a Generator on a sound device, locked to the clock."""

    def __init__(self, gen, clock, device=None, exclusive=False):
        import sounddevice as sd
        self.gen, self.clock = gen, clock
        self.n, self.t0, self.lat, self.note = 0, None, 0.1, ""
        self.stream = sd.OutputStream(
            samplerate=gen.fs, channels=2, dtype="float32", device=device,
            blocksize=gen.fs // 20, latency="high", callback=self._callback,
            extra_settings=sd.WasapiSettings(exclusive=True) if exclusive else None)

    def _callback(self, outdata, frames, ti, status):
        if status:
            print("audio:", status, file=sys.stderr)
        # Time until this buffer reaches the DAC. WDM-KS reports outputBufferDacTime on a
        # different time base than currentTime (difference = -PC uptime), which made the
        # encoded time days off and jump every second or two; use the stream's latency then.
        lat = ti.outputBufferDacTime - ti.currentTime
        if not 0.0 <= lat < 2.0:
            lat = self.lat
            if not self.note:
                self.note = (f"driver gives no usable DAC timestamp, assuming "
                             f"{lat*1000:.0f} ms output latency")
                print("note:", self.note, file=sys.stderr)
        est = self.clock.now() + lat - self.n / self.gen.fs
        if self.t0 is None or abs(est - self.t0) > 0.5:
            self.t0 = est
        else:                                       # follow sound-card clock drift smoothly
            self.t0 += 0.02 * (est - self.t0)
        outdata[:] = self.gen.render(self.t0 + self.n / self.gen.fs, frames)
        self.n += frames

    def start(self):
        self.lat = self.stream.latency
        self.stream.start()

    @property
    def active(self):
        return self.stream.active

    def close(self):
        self.stream.close()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()


def play(gen, clock, device, exclusive):
    with Player(gen, clock, device, exclusive):
        print(f"Transmitting {gen.carrier/1000:g} kHz at {gen.fs} Hz. Ctrl+C to stop.")
        last = -1
        while True:
            t = clock.now()
            sec = int(t % 60)
            if sec != last:
                last = sec
                print(f"\r{fmt(t)} UTC  second {sec:02d}", end="", flush=True)
            time.sleep(0.05)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("protocol", nargs="?", choices=PROTOCOLS)
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--device", type=int, help="output device index (see --list-devices)")
    ap.add_argument("--exclusive", action="store_true",
                    help="WASAPI exclusive mode (bypasses the Windows mixer/resampler; "
                         "use with a WASAPI device)")
    ap.add_argument("--rate", type=int, default=192000, help="sample rate (default 192000)")
    ap.add_argument("--carrier", type=float, help="override carrier frequency in Hz")
    ap.add_argument("--offset", type=float,
                    help="hours from UTC of the local time to encode, DST off "
                         "(e.g. --offset 8 for Singapore). Set the watch's home city to the "
                         "station's: Berlin, London, Hong Kong, Tokyo or, for wwvb, Denver")
    ap.add_argument("--volume", type=float, default=0.9)
    ap.add_argument("--ramp", type=float, default=2.0,
                    help="rise/fall time of the keying edges in ms (default 2; 0 = hard steps)")
    ap.add_argument("--bridged", action="store_true",
                    help="drive right channel in antiphase (2x voltage across a loop "
                         "between tip and ring)")
    ap.add_argument("--ntp", nargs="+", default=["pool.ntp.org", "time.google.com",
                                                 "time.cloudflare.com"])
    ap.add_argument("--wav", help="write a WAV file instead of playing")
    ap.add_argument("--seconds", type=int, default=180, help="WAV length")
    a = ap.parse_args()

    if a.list_devices:
        return list_devices()
    if not a.protocol:
        ap.error("protocol required")
    need = 2 * (a.carrier or PROTOCOLS[a.protocol][0])
    if a.rate <= need:
        ap.error(f"--rate must exceed {need:.0f} Hz for this carrier")

    set_offset(a.offset)
    clock = NtpClock(a.ntp)
    gen = Generator(a.protocol, a.rate, a.carrier, a.volume, a.bridged, a.ramp)
    if a.wav:
        start = (int(clock.now()) // 60 + 1) * 60
        return write_wav(gen, a.wav, start, a.seconds)
    try:
        play(gen, clock, a.device, a.exclusive)
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
