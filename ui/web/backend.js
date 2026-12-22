/* Browser-only page: does in the browser what webui.py does on a computer. Same answers, so device.js is shared. */
window.BACKEND = (() => {
  const code = (id) => document.getElementById(id).textContent;
  const perf = () => performance.now() / 1000;

  // ---- time: the Date header of our own web server, which only has whole seconds. Each answer says the server's
  // clock was within one second of a known moment; asking right when a second should turn over halves the doubt.
  const clock = { off: null, err: null, source: '', base: 0, busy: false };
  const wall = () => Date.now() / 1000 - perf();       // changes when the device slept or its clock was set
  const now = () => perf() + clock.off;
  async function sync() {
    if (clock.busy) return;
    clock.busy = true;
    let lo = -Infinity, hi = Infinity, rtt = 0.1;
    try {
      for (let i = 0; i < 12; i++) {
        if (hi - lo < Infinity) {
          const p = perf() + rtt / 2, frac = ((p + (lo + hi) / 2) % 1 + 1) % 1;
          await new Promise((r) => setTimeout(r, (1 - frac) * 1000));
        }
        const sent = perf();
        const r = await fetch(location.pathname, { method: 'HEAD', cache: 'no-store', signal: AbortSignal.timeout(5000) });
        const got = perf(), d = Date.parse(r.headers.get('Date')) / 1000;
        if (!r.ok || !isFinite(d)) throw new Error('no time in the answer');
        rtt = got - sent;
        const l = d - got, h = d + 1 - sent;
        if (l > hi || h < lo) { lo = l; hi = h; } else { lo = Math.max(lo, l); hi = Math.min(hi, h); }
        if (hi - lo < rtt + 0.03) break;
      }
      clock.off = (lo + hi) / 2; clock.err = (hi - lo) / 2;
      clock.source = `${location.host}, within ${Math.max(1, Math.round(clock.err * 1000))} ms`;
    } catch (e) {
      if (clock.off === null || !clock.source || Math.abs(wall() - clock.base) > 0.25) { clock.off = wall(); clock.source = ''; clock.err = null; }
    }
    clock.base = wall();
    clock.busy = false;
  }
  sync();
  setInterval(sync, 15 * 60 * 1000);

  // ---- sound
  let ctx = null, node = null, playing = null, error = '', timer = null, wake = null, hw = 0;
  const AC = window.AudioContext || window.webkitAudioContext;
  const offset = (o) => (o == null || o === 'auto' ? null : +o);

  // time at which audio sample 0 left (or would have left) the output
  function anchor() {
    let c = ctx.currentTime - (ctx.outputLatency || ctx.baseLatency || 0), p = perf();
    const s = ctx.getOutputTimestamp ? ctx.getOutputTimestamp() : null;
    if (s && s.performanceTime > 0 && Math.abs(s.contextTime - ctx.currentTime) < 2 && Math.abs(s.performanceTime / 1000 - p) < 2) { c = s.contextTime; p = s.performanceTime / 1000; }
    return p + clock.off - c;
  }

  async function stop() {
    const c = ctx;
    ctx = node = playing = null;
    clearInterval(timer);
    if (wake) { wake.release().catch(() => {}); wake = null; }
    if (c) await c.close();
  }

  async function start(f) {
    if (!AC || !window.AudioWorkletNode) throw new Error('This browser is too old to make the signal. Update it or try another one.');
    if (navigator.audioSession) navigator.audioSession.type = 'playback';   // iPhone: play with the silent switch on
    const c = ctx = new AC({ latencyHint: 'playback' });                   // created during the tap, or browsers block it
    const url = URL.createObjectURL(new Blob([code('js-code'), code('js-worklet')], { type: 'text/javascript' }));
    try {
      await Promise.all([c.resume(), c.audioWorklet.addModule(url)]);
      const tone = WatchCode.tone(f.protocol, c.sampleRate);
      node = new AudioWorkletNode(c, 'watch-signal', { numberOfInputs: 0, outputChannelCount: [2], processorOptions: {
        proto: f.protocol, offset: offset(f.offset), hz: tone.hz, volume: f.volume / 100, bridged: f.bridged === '1' } });
      node.connect(c.destination);
    } catch (e) { await stop(); throw e; } finally { URL.revokeObjectURL(url); }
    playing = { protocol: f.protocol, rate: c.sampleRate, offset: offset(f.offset) };
    hw = c.sampleRate; error = '';
    const n = node, tell = () => { if (ctx === c && c.state === 'running' && c.currentTime > 0.2) n.port.postMessage(anchor()); };
    timer = setInterval(tell, 500);
    c.onstatechange = () => { if (ctx === c && c.state !== 'running') { stop(); error = 'The browser stopped the sound. Keep this page open and press Start again.'; } };
    if (navigator.wakeLock) navigator.wakeLock.request('screen').then((w) => { if (ctx === c) wake = w; else w.release(); }).catch(() => {});
  }

  return {
    web: true,
    async devices() {                                    // the browser plays at the rate the system's output runs at
      if (!AC) return [];
      const c = new AC(); hw = c.sampleRate; await c.close();
      return [{ id: 0, name: "This device's sound output", api: `${hw / 1000} kHz`, rates: [hw], exclusive: [] }];
    },
    tone: (proto) => (hw ? WatchCode.tone(proto, hw) : null),
    rate: () => hw,
    async send(action, f) {
      try { await (action === 'start' ? start(f) : stop()); if (action === 'stop') error = ''; return { ok: true }; }
      catch (e) { return { ok: false, error: 'The sound could not start: ' + e.message }; }
    },
    async status(q) {
      if (clock.off !== null && !clock.busy && Math.abs(wall() - clock.base) > 0.25) sync();
      const s = { running: !!playing, playing, error, note: '', ready: clock.off !== null };
      if (!s.ready) return s;
      const t = now(), proto = playing ? playing.protocol : q.get('protocol'), off = playing ? playing.offset : offset(q.get('offset'));
      const m0 = Math.floor(t / 60) * 60;
      return Object.assign(s, { now: t, ntp: clock.source, pc_off_ms: Math.round(1000 * (t - Date.now() / 1000)), err_ms: 1000 * (clock.err || 0),
        protocol: proto, m0, frame: WatchCode.frame(proto, m0, off), station_offset: WatchCode.stationOffset(proto, t, off) });
    },
  };
})();
