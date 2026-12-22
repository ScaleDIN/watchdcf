(() => {
  // Browser-only page: ui/web/backend.js makes the signal. Otherwise webui.py on the computer does.
  const B = window.BACKEND || {
    status: (q) => K.getJSON('/status.json?' + q),
    devices: (rescan) => K.getJSON('/devices.json' + (rescan ? '?rescan=1' : ''), 30000),
    async send(action, data) { const r = await K.post('/' + action, data); return { ok: r.ok, error: (await r.json()).error }; },
  };
  const $ = K.$, form = $('form');
  K.init({ storePrefix: 'watchdcf-' });

  // zones: home time zones (standard time) of a watch that listens to the station.
  // std: the station's own zone, city: a home city in it, dst: the signal follows daylight saving.
  const STATIONS = [
    { id: 'dcf77', name: 'Germany (DCF77)', where: 'Mainflingen', khz: 77.5, home: 'Home zone +0, +1, +2', zones: [0, 1, 2], std: 1, city: 'Berlin', dst: true },
    { id: 'msf', name: 'England (MSF)', where: 'Anthorn', khz: 60, home: 'Home zone +0, +1, +2', zones: [0, 1, 2], std: 0, city: 'London', dst: true },
    { id: 'bpc', name: 'China (BPC)', where: 'Shangqiu', khz: 68.5, home: 'Home zone +8', zones: [8], std: 8, city: 'Hong Kong' },
    { id: 'jjy40', name: 'Japan (JJY 40)', where: 'Fukushima', khz: 40, home: 'Home zone +9', zones: [9], std: 9, city: 'Tokyo' },
    { id: 'jjy60', name: 'Japan (JJY 60)', where: 'Fukuoka/Saga', khz: 60, home: 'Home zone +9', zones: [9], std: 9, city: 'Tokyo' },
    { id: 'wwvb', name: 'United States (WWVB)', where: 'Fort Collins', khz: 60, home: 'Home zone −8 to −5', zones: [-8, -7, -6, -5], std: null, city: 'Denver', dst: true },
  ];
  const station = (id) => STATIONS.find((s) => s.id === id);
  const offName = (h) => 'UTC' + (h < 0 ? '−' : '+') + Math.floor(Math.abs(h)) + (h % 1 ? ':' + Math.round(Math.abs(h) % 1 * 60) : '');

  // This browser's time zone: standard offset, offset now, and whether it uses daylight saving at all.
  function myZone(d = new Date()) {
    const at = (m) => -new Date(d.getFullYear(), m, 1).getTimezoneOffset() / 60;
    return { std: Math.min(at(0), at(6)), now: -d.getTimezoneOffset() / 60, dst: at(0) !== at(6) };
  }
  // Where nothing is in range, JJY 40 is the easiest: lowest frequency, deep modulation, no daylight saving.
  const suggest = (z) => (STATIONS.find((s) => s.zones.includes(z.std)) || station('jjy40')).id;

  // "+8", "-3:30", "5.75", "UTC+8" -> hours, or null when it isn't an offset
  function parseUtc(text) {
    const m = /^(?:utc|gmt)?([+-]?)(\d{1,2})(?::([0-5]\d)|(\.\d+))?$/i.exec(text.replace(/\s/g, '').replace('−', '-'));
    if (!m) return null;
    const h = (m[1] === '-' ? -1 : 1) * (+m[2] + (m[3] ? m[3] / 60 : +(m[4] || 0)));
    return h >= -12 && h <= 14 ? h : null;
  }

  // What to set on the watch. offset: 'auto' (the station's own time), or the hours from UTC to send, DST included.
  // Don't count on a watch converting the time when its home city is changed after receiving: one user's stayed on
  // Japan time. So a custom time goes with the station's home city, and stays there. Returns [text, class].
  function zoneAdvice(s, offset, z) {
    if (offset === null) return ['Type the UTC offset as hours, for example +8, -3:30 or 5:45.', 'bad'];
    if (offset !== 'auto') {
      const other = offset !== z.now;
      return [(other ? `This sends ${offName(offset)}, but this device is on ${offName(z.now)}. ` : '')
        + `Set the watch's home city to ${s.city} with daylight saving off, and leave it there. It will show ${other ? 'the time sent' : 'your time'}; its world times will be off.`
        + (z.dst ? ' Repeat this when your clocks change.' : ''), other ? 'warn' : ''];
    }
    if (s.zones.includes(z.std)) {
      return [`Your time zone (${offName(z.now)}) uses this station. Set the watch's home city to your own and it will show your time.`
        + (s.dst && !z.dst ? ' Your area has no daylight saving, so turn it off on the watch.' : ''), ''];
    }
    return [`This station's own time is not yours (${offName(z.now)}), so the watch may be hours off. Choose "My location" to send your time.`, 'warn'];
  }
  K.zone = { myZone, suggest, parseUtc, advice: (id, offset, z) => zoneAdvice(station(id), offset, z) };

  $('stations').innerHTML = STATIONS.map((s) =>
    `<label><input type="radio" name="protocol" value="${s.id}"><b>${s.name}</b><span>${s.home}</span><span>${s.where}, ${s.khz} kHz</span></label>`).join('');

  // Remember choices in this browser; first visit: the station for this computer's time zone.
  const saved = K.store.get('form', B.web ? { volume: 100 } : {});
  form.elements.protocol.value = station(saved.protocol) ? saved.protocol : suggest(myZone());
  for (const k of ['volume', 'exclusive', 'bridged', 'rate']) if (saved[k] != null) form.elements[k].value = saved[k];
  $('tmode').value = saved.tmode || (station(form.elements.protocol.value).zones.includes(myZone().std) ? 'station' : 'location');
  K.stepper($('volume'));

  let devices = [], st = {}, clockDiff = 0, busy = false, online = false, frameKey = '';
  const val = (k) => form.elements[k].value;
  const device = () => devices.find((d) => String(d.id) === $('device').value);
  const signed = (h) => offName(h).slice(3).replace('−', '-');

  // The offset to send: 'auto', hours, or null while the typed one isn't valid
  function offset() {
    if (val('tmode') === 'station') return 'auto';
    if (val('tmode') === 'location') return myZone().now;
    const h = parseUtc(val('utc'));
    return h === null ? null : h + +val('dst');
  }

  // The offset fields always show what is being sent; they can be edited in Manual only.
  function timeFields() {
    const mode = val('tmode'), z = myZone(), s = station(val('protocol'));
    if (mode === 'manual') return;
    let std = z.std, now = z.now;
    if (mode === 'station') {
      std = s.std || 0;
      now = st.protocol === s.id && st.station_offset != null && !st.running ? st.station_offset / 3600 : std;
    }
    $('utc').value = signed(std); $('dst').value = now > std ? '1' : '0';
  }
  const devKey = (d) => d.api + '|' + d.name;
  const usable = (d, rate) => (d.wasapi && val('exclusive') === '1' ? d.exclusive : d.rates).includes(rate) && !d.mixer;
  const best = (d) => (!usable(d, 192000) ? 0 : d.wasapi ? 2 : 1);

  function remember() {
    const f = { device: device() ? devKey(device()) : saved.device };
    for (const k of ['protocol', 'tmode', 'volume', 'exclusive', 'bridged', 'rate']) f[k] = val(k);
    if (f.tmode === 'manual') { f.utc = val('utc'); f.dst = val('dst'); }
    Object.assign(saved, f);
    K.store.set('form', f);
  }

  function showDevices() {
    if (B.web) {
      $('device').innerHTML = devices.map((d) => `<option value="${d.id}">${K.esc(d.name)} (${d.api})</option>`).join('') || '<option value="">This browser has no sound output</option>';
      return devNote();
    }
    const cur = $('device').value || String((devices.find((d) => devKey(d) === saved.device) || {}).id ?? '');
    const list = [...devices].sort((a, b) => best(b) - best(a));
    const opt = (d) => `<option value="${d.id}">${K.esc(d.name)} (${K.esc(d.api.replace('Windows ', ''))})</option>`;
    const good = list.filter(best), rest = list.filter((d) => !best(d));
    $('device').innerHTML = !list.length ? '<option value="">No sound outputs found</option>'
      : (good.length ? `<optgroup label="192 kHz">${good.map(opt).join('')}</optgroup>` : '')
      + (rest.length ? `<optgroup label="Probably not suitable">${rest.map(opt).join('')}</optgroup>` : '');
    if (list.some((d) => String(d.id) === cur)) $('device').value = cur;
    devNote();
  }

  function devNote() {
    const d = device(), n = $('devNote'), rate = +val('rate');
    let t = '', c = '';
    if (B.web && d) {
      const s = station(val('protocol')), tone = B.tone(s.id), k = (x) => +(x / 1000).toFixed(2) + ' kHz';
      if (tone.n === 1) t = `Runs at ${k(B.rate())}, fast enough to send the real ${k(tone.hz)} signal.`;
      else {
        t = `Runs at ${k(B.rate())}, too slow for ${s.khz} kHz. It will play ${k(tone.hz)} and rely on a weak harmonic leaking out at ${s.khz} kHz, which often doesn't work. If you can, set the output to 192 kHz in the system's sound settings.`;
        c = 'warn';
      }
    } else if (!d) t = devices.length ? '' : 'Plug in a sound card and press "Find devices again".';
    else if (d.mixer) { t = 'Windows resamples this output, which usually removes the signal. Pick a WASAPI or WDM-KS one if you can.'; c = 'warn'; }
    else if (!usable(d, rate)) { t = `This output doesn't accept ${rate / 1000} kHz` + (d.wasapi && val('exclusive') !== '1' ? '. Try turning exclusive mode on.' : '.'); c = 'warn'; }
    else t = `Accepts ${rate / 1000} kHz.`;
    n.textContent = t; n.className = 'msg ' + c;
  }

  async function loadDevices(rescan) {
    $('rescan').disabled = true;
    try { devices = await B.devices(rescan); showDevices(); }
    catch (e) { $('devNote').textContent = 'Could not list the sound devices: ' + e.message; $('devNote').className = 'msg bad'; }
    controls();
  }

  function message(t, c) { $('msg').textContent = t; $('msg').className = 'msg ' + (c || ''); }

  function controls() {
    const run = !!st.running, off = run || busy || !online;
    for (const el of form.elements) if (el !== $('go') && el.type !== 'button') el.disabled = off;
    $('utc').disabled = $('dst').disabled = off || val('tmode') !== 'manual';
    if (device() && !device().wasapi) $('exclusive').disabled = true;
    $('rescan').disabled = off;
    $('go').disabled = busy || !online || (!run && (!st.ready || !device() || offset() === null));
    $('go').textContent = run ? 'Stop' : 'Start sending';
    $('go').classList.toggle('stop', run);
  }

  form.addEventListener('change', (e) => {
    if (e.target === $('tmode') && val('tmode') === 'manual' && saved.utc != null) { $('utc').value = saved.utc; $('dst').value = saved.dst; }
    timeFields(); remember(); devNote(); controls(); poll();
  });
  $('utc').addEventListener('input', () => { controls(); tick(); });
  $('rescan').onclick = () => loadDevices(true);
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (busy) return;
    const run = st.running;
    // read before controls() disables the fields
    const data = { protocol: val('protocol'), device: val('device'), volume: val('volume'), rate: val('rate'), bridged: val('bridged'),
      offset: offset(), exclusive: device() && device().wasapi ? val('exclusive') : '0' };
    busy = true; message(run ? 'Stopping…' : 'Starting…'); controls();
    try {
      const r = await B.send(run ? 'stop' : 'start', run ? {} : data);
      message(r.ok ? (run ? 'Stopped.' : 'Sending. Start a manual receive on the watch now.') : r.error, r.ok ? '' : 'bad');
    } catch (err) { message('No answer from WatchDCF. Is it still running?', 'bad'); }
    busy = false;
    await poll();
    controls();
  };

  async function poll() {
    try {
      const q = new URLSearchParams({ protocol: val('protocol'), offset: offset() ?? 'auto' });
      const was = st.running;
      st = await B.status(q);
      if (!online && $('msg').classList.contains('bad')) message('');
      online = true;
      if (st.ready) clockDiff = st.now - Date.now() / 1000;
      if (st.running && form.elements.protocol.value !== st.playing.protocol) form.elements.protocol.value = st.playing.protocol;
      if (st.error) message(st.error, 'bad');
      else if (st.running && !was && !busy && !$('msg').textContent) message('Sending.');
    } catch (e) { online = false; st = {}; message(e.message === 'HTTP 403' ? 'WatchDCF was restarted. Open the new phone link shown on the computer.' : 'No answer from WatchDCF. Is it still running?', 'bad'); }
    phone(); timeFields(); controls(); drawFrame(); tick();
  }

  const onPC = ['127.0.0.1', 'localhost'].includes(location.hostname);
  let phoneKey = null;
  function phone() {
    const links = st.phone, key = JSON.stringify(links || 0);
    if (!online || key === phoneKey) return;
    phoneKey = key;
    if (!onPC) $('d-phone').style.display = 'none';
    $('phoneNote').textContent = links ? 'On the same WiFi, open this address in the phone\'s browser. The computer still makes the signal; the phone is the remote control.'
      : 'To control this from a phone on the same WiFi, close WatchDCF and start it with: py webui.py --phone';
    $('phoneLinks').innerHTML = (links || []).map((l) => `<a href="${K.esc(l)}">${K.esc(l)}</a>`).join('');
  }

  function drawFrame() {
    const key = st.frame ? st.frame.join('') : '';
    if (key === frameKey) return;
    frameKey = key;
    $('strip').innerHTML = (st.frame || Array(60).fill('')).map((s, i) => {
      const stops = [...s].map((c, k) => `var(${c === '1' ? '--acc' : '--grid'}) ${k * 10}% ${k * 10 + 10}%`).join(',');
      return `<div title="Second ${i}"${s ? ` style="background:linear-gradient(90deg,${stops})"` : ''}></div>`;
    }).join('');
  }

  const DAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  function tick() {
    const now = Date.now() / 1000 + clockDiff, ok = online && st.ready, s = station(st.protocol);
    K.pill('air', !online ? 'Offline' : st.running ? 'Sending' : 'Not sending', !online ? 'bad' : st.running ? 'ok' : '');
    K.pill('ntp', !ok ? 'Getting time…' : st.ntp ? 'Internet time' : B.web ? 'Device clock only' : 'PC clock only', ok && st.ntp ? 'ok' : 'warn');
    $('ntp').title = !ok ? '' : st.ntp ? st.ntp : 'No time server answered, so this device\'s own clock is used. It may be off.';
    const iso = (t) => new Date(t * 1000).toISOString();
    const sent = ok && s ? now + st.station_offset : null;
    const near = Math.max(20, Math.ceil(st.err_ms || 0));
    const h = s ? st.station_offset / 3600 : 0;
    $('tiles').innerHTML =
      K.tile('Time in the signal', sent ? iso(sent).slice(11, 19) : '—', sent ? DAY[new Date(sent * 1000).getUTCDay()] + ' ' + iso(sent).slice(0, 10) + ', ' + (h ? offName(h) : 'UTC') : '')
      + K.tile('Your time', ok ? K.hms(now) : '—', ok ? offName(myZone().now) + ' (UTC ' + iso(now).slice(11, 16) + ')' : '')
      + K.tile('Carrier', s ? s.khz + ' kHz' : '—', s ? (B.web && B.rate() && B.tone(s.id).n > 1 ? 'only as a harmonic' : s.where) : '')
      + K.tile(B.web ? 'Device clock is' : 'PC clock is', !ok || !st.ntp ? '—' : Math.abs(st.pc_off_ms) < near ? 'on time' : (Math.abs(st.pc_off_ms) / 1000).toFixed(2) + ' s', !ok || !st.ntp ? '' : Math.abs(st.pc_off_ms) < near ? `within ${near} ms` : (st.pc_off_ms > 0 ? 'slow' : 'fast') + ', corrected in the signal');
    const pick = station(val('protocol')), [zt, zc] = zoneAdvice(pick, offset(), myZone());
    if ($('zone').textContent !== zt) { $('zone').textContent = zt; $('zone').className = 'msg zone ' + zc; }
    const sec = ok ? Math.floor(now) % 60 : -1;
    [...$('strip').children].forEach((e, i) => e.classList.toggle('now', i === sec));
    $('fh').textContent = st.running ? "This minute's signal" : "This minute's signal (preview)";
    $('fnote').textContent = 'Each box is one second. Its pattern carries one piece of the time and date'
      + (st.protocol === 'bpc' ? '; BPC repeats every 20 seconds.' : '; the whole message takes a minute.');
  }

  if (val('tmode') === 'manual') { $('utc').value = saved.utc ?? ''; $('dst').value = saved.dst ?? '0'; }
  timeFields(); drawFrame(); controls();
  poll().then(() => loadDevices(false));
  setInterval(() => { if (!busy) poll(); }, 1000);
  setInterval(tick, 200);
})();
