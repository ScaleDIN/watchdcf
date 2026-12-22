/* The time codes, ported from watchdcf.py for the browser-only page. Runs in the page, in the audio
   thread and in node (tests), so it uses nothing but the language itself. */
globalThis.WatchCode = (() => {
  const DAY = 86400;
  const utc = (y, mo, d, h) => Date.UTC(y, mo - 1, d, h) / 1000;
  const date = (t) => { const d = new Date(t * 1000);
    return { y: d.getUTCFullYear(), mo: d.getUTCMonth() + 1, d: d.getUTCDate(), h: d.getUTCHours(), mi: d.getUTCMinutes(), wd: d.getUTCDay() }; };
  const sunday = (y, mo, n) => {                    // n-th Sunday of the month (0 = first), -1 = last
    const first = 1 + (7 - new Date(Date.UTC(y, mo - 1, 1)).getUTCDay()) % 7;
    if (n >= 0) return first + 7 * n;
    const days = new Date(Date.UTC(y, mo, 0)).getUTCDate();
    return first + 7 * Math.floor((days - first) / 7);
  };
  const euDst = (t) => { const y = date(t).y; return t >= utc(y, 3, sunday(y, 3, -1), 1) && t < utc(y, 10, sunday(y, 10, -1), 1); };
  const usDst = (t) => { const y = date(t).y; return t >= utc(y, 3, sunday(y, 3, 1), 9) && t < utc(y, 11, sunday(y, 11, 0), 8); };

  const put = (b, at, value, weights) => {
    const order = weights.map((w, i) => [w, i]).sort((x, y) => y[0] - x[0]);
    for (const [w, i] of order) { b[at + i] = value >= w ? 1 : 0; if (value >= w) value -= w; }
  };
  const sum = (b, from, to) => b.slice(from, to).reduce((x, y) => x + y, 0);
  const zeros = () => Array(60).fill(0);
  const reduced = (n) => '0'.repeat(n) + '1'.repeat(10 - n);     // reduced for the first n tenths of the second
  const full = (n) => '1'.repeat(n) + '0'.repeat(10 - n);
  const yday = (t) => Math.floor((t - utc(date(t).y, 1, 1, 0)) / DAY) + 1;
  const LSB = [1, 2, 4, 8, 10, 20, 40, 80], MSB = [80, 40, 20, 10, 8, 4, 2, 1];

  function dcf77(m0, off) {
    const e = m0 + 60, dst = off === null && euDst(e), b = zeros();
    const t = date(e + (off === null ? (dst ? 7200 : 3600) : Math.trunc(off * 3600)));
    b[16] = +(off === null && euDst(e) !== euDst(e + 3600));
    b[17] = +dst; b[18] = +!dst; b[20] = 1;
    put(b, 21, t.mi, LSB.slice(0, 7)); b[28] = sum(b, 21, 28) & 1;
    put(b, 29, t.h, LSB.slice(0, 6)); b[35] = sum(b, 29, 35) & 1;
    put(b, 36, t.d, LSB.slice(0, 6)); put(b, 42, t.wd || 7, [1, 2, 4]);
    put(b, 45, t.mo, LSB.slice(0, 5)); put(b, 50, t.y % 100, LSB); b[58] = sum(b, 36, 58) & 1;
    return b.map((x, i) => reduced(i === 59 ? 0 : x ? 2 : 1));
  }

  function msf(m0, off) {
    const e = m0 + 60, dst = off === null && euDst(e), a = zeros(), b = zeros();
    const t = date(e + (off === null ? (dst ? 3600 : 0) : Math.trunc(off * 3600)));
    put(a, 17, t.y % 100, MSB); put(a, 25, t.mo, MSB.slice(3)); put(a, 30, t.d, MSB.slice(2));
    put(a, 36, t.wd, [4, 2, 1]); put(a, 39, t.h, MSB.slice(2)); put(a, 45, t.mi, MSB.slice(1));
    for (let i = 53; i < 59; i++) a[i] = 1;
    b[53] = +(off === null && euDst(m0) !== euDst(m0 + 3660));
    b[54] = 1 - (sum(a, 17, 25) & 1); b[55] = 1 - (sum(a, 25, 36) & 1);
    b[56] = 1 - (sum(a, 36, 39) & 1); b[57] = 1 - (sum(a, 39, 52) & 1); b[58] = +dst;
    return a.map((x, i) => (i ? '0' + (1 - x) + (1 - b[i]) + '1111111' : reduced(5)));
  }

  // minute, hour and day of year: the same in WWVB and JJY
  function common(b, t) {
    const n = yday(t), d = date(t);
    put(b, 1, Math.floor(d.mi / 10) * 10, [40, 20, 10]); put(b, 5, d.mi % 10, [8, 4, 2, 1]);
    put(b, 12, Math.floor(d.h / 10) * 10, [20, 10]); put(b, 15, d.h % 10, [8, 4, 2, 1]);
    put(b, 22, Math.floor(n / 100) * 100, [200, 100]); put(b, 25, Math.floor(n % 100 / 10) * 10, [80, 40, 20, 10]);
    put(b, 30, n % 10, [8, 4, 2, 1]);
    return d;
  }
  const marker = (i) => i === 0 || i % 10 === 9;

  function wwvb(m0, off) {
    const b = zeros(), d = common(b, m0 + (off === null ? 0 : Math.trunc((off + 7) * 3600))), day0 = m0 - m0 % DAY;
    b[36] = b[38] = 1;
    put(b, 45, Math.floor(d.y % 100 / 10) * 10, [80, 40, 20, 10]); put(b, 50, d.y % 10, [8, 4, 2, 1]);
    b[55] = +(new Date(Date.UTC(d.y, 2, 0)).getUTCDate() === 29);
    if (off === null) { b[57] = +usDst(day0 + DAY); b[58] = +usDst(day0); }
    return b.map((x, i) => reduced(marker(i) ? 8 : x ? 5 : 2));
  }

  function jjy(m0, off) {
    const b = zeros(), d = common(b, m0 + Math.trunc((off === null ? 9 : off) * 3600));
    b[36] = sum(b, 12, 19) & 1; b[37] = sum(b, 1, 9) & 1;
    put(b, 41, Math.floor(d.y % 100 / 10) * 10, [80, 40, 20, 10]); put(b, 45, d.y % 10, [8, 4, 2, 1]);
    put(b, 50, d.wd, [4, 2, 1]);
    return b.map((x, i) => full(marker(i) ? 2 : x ? 5 : 8));
  }

  function bpc(m0, off) {
    const t = date(m0 + Math.trunc((off === null ? 8 : off) * 3600)), y = t.y % 100, wd = t.wd || 7, out = [];
    const odd = (q) => q.reduce((n, x) => n + (x & 1) + (x >> 1), 0) & 1;
    for (let k = 0; k < 3; k++) {
      const h = t.h % 12;
      const p = [k, 0, h >> 2, h & 3, t.mi >> 4, t.mi >> 2 & 3, t.mi & 3, wd >> 2, wd & 3];
      const q = [t.d >> 4, t.d >> 2 & 3, t.d & 3, t.mo >> 2, t.mo & 3, y >> 4 & 3, y >> 2 & 3, y & 3];
      out.push(reduced(0), ...[...p, 2 * (t.h >= 12) + odd(p), ...q, 2 * (y >> 6) + odd(q)].map((x) => reduced(x + 1)));
    }
    return out;
  }

  const P = {   // carrier Hz, frame function, reduced level
    dcf77: [77500, dcf77, 0.15], msf: [60000, msf, 0], wwvb: [60000, wwvb, 0.14],
    jjy40: [40000, jjy, 0.1], jjy60: [60000, jjy, 0.1], bpc: [68500, bpc, 0.316],
  };
  return {
    P,
    // off: hours from UTC to send, or null for the station's own time
    frame: (proto, m0, off) => P[proto][1](m0, off),
    stationOffset(proto, t, off) {
      if (off !== null) return Math.trunc(off * 3600);
      if (proto === 'wwvb') return 0;
      if (proto === 'dcf77' || proto === 'msf') return 3600 * ((proto === 'dcf77') + euDst(t));
      return 3600 * (proto === 'bpc' ? 8 : 9);
    },
    // What this sample rate can send: the carrier itself, or carrier/3, /5, ... whose harmonic is the carrier.
    // 0.45: stay clear of the output filter just below half the sample rate.
    tone(proto, rate) {
      const f = P[proto][0];
      if (f < rate / 2) return { hz: f, n: 1 };
      let n = 3;
      while (f / n > 0.45 * rate) n += 2;
      return { hz: f / n, n };
    },
  };
})();
