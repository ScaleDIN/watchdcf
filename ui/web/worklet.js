/* Audio thread of the browser-only page: makes the signal sample by sample, so a throttled background tab
   doesn't disturb it. Silent until the page has sent t0, the time at which audio sample 0 is heard. */
registerProcessor('watch-signal', class extends AudioWorkletProcessor {
  constructor({ processorOptions: o }) {
    super();
    this.o = o;
    this.t0 = o.t0 ?? null;
    this.phase = 0; this.minute = null; this.bits = ''; this.pos = null;
    this.low = WatchCode.P[o.proto][2];
    this.port.onmessage = ({ data }) => {              // jump to a new time, or follow small drifts smoothly
      this.t0 = this.t0 === null || Math.abs(data - this.t0) > 0.5 ? data : this.t0 + 0.1 * (data - this.t0);
    };
  }

  process(_, [out]) {
    if (this.t0 === null) return true;
    const { o } = this, L = out[0], R = out[1], ramp = 0.002, step = 1 / (ramp * sampleRate);
    for (let i = 0; i < L.length; i++) {
      const t = this.t0 + (currentFrame + i) / sampleRate + ramp / 2;   // half a ramp early: edges are centred
      const m = Math.floor(t / 60);
      if (m !== this.minute) { this.minute = m; this.bits = WatchCode.frame(o.proto, m * 60, o.offset).join(''); }
      const on = this.bits[Math.min(599, Math.floor((t - m * 60) * 10))] === '1' ? 1 : 0;
      this.pos = this.pos === null ? on : Math.min(1, Math.max(0, this.pos + (on ? step : -step)));
      const env = this.low + (1 - this.low) * (this.pos - Math.sin(2 * Math.PI * this.pos) / (2 * Math.PI));
      this.phase = (this.phase + o.hz / sampleRate) % 1;
      L[i] = o.volume * env * Math.sin(2 * Math.PI * this.phase);
      if (R) R[i] = o.bridged ? -L[i] : L[i];
    }
    return true;
  }
});
