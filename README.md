# WatchDCF

Set a radio-controlled watch or clock from your computer's sound card, wherever you are.

WatchDCF gets the time from the internet, builds the same time code a longwave station sends,
and plays it as a 40 to 77.5 kHz carrier into a loop of wire next to the watch.

| | |
|---|---|
| **PC version (recommended)** | [Simple step-by-step guide](GUIDE.md) for Windows. Sends the real radio frequency. |
| **Quick version** | [Open it in your browser](https://scaledin.github.io/watchdcf/). Nothing to install, but it often won't work on phones. |

![The WatchDCF web page](docs/screenshot.jpg)

| Watch's home time zone | Station | Protocol |
|---|---|---|
| +0, +1, +2 | Mainflingen, Germany, 77.5 kHz | `dcf77` |
| +0, +1, +2 | Anthorn, England, 60 kHz | `msf` |
| +8 | Shangqiu, China, 68.5 kHz | `bpc` |
| +9 | Fukushima, Japan, 40 kHz | `jjy40` |
| +9 | Fukuoka/Saga, Japan, 60 kHz | `jjy60` |
| −8, −7, −6, −5 | Fort Collins, USA, 60 kHz | `wwvb` |

**Status:** JJY has set a real watch. The other protocols decode correctly in software but haven't
been confirmed on a watch yet. Neither has the browser version.

## What you need

- A computer with Python 3.10 or newer. It has been used on Windows 11.
- A sound output that really runs at 192 kHz. 96 kHz is enough for `jjy40` only.
- A loop of wire connected to that output, right next to the watch. Don't short the output: check
  what load your sound card can drive, and add a series resistor if in doubt.

## Start

**Windows:** double-click `WatchDCF.bat`. It offers to install Python if needed, sets itself up in a `.venv`
folder here, and opens the page. The [guide](GUIDE.md) explains every step.

**By hand, or on other systems:**

```
pip install -r requirements.txt
python webui.py
```

On Windows, use `py` if `python` opens the Microsoft Store. The page opens at http://127.0.0.1:8768/:

1. Pick the station for your watch's home time zone.
2. Choose the time to send, and set the watch's home city as the page says.
3. Pick a sound output listed under **192 kHz**.
4. Press **Start sending**, then start a manual receive on the watch.

### From a phone

```
python webui.py --phone
```

This prints a private link. Open it in the browser of a phone on the same WiFi. The phone is the remote
control; the computer still makes the signal. Windows may ask whether Python may use the network: allow
private networks only. The link changes each time WatchDCF starts. The connection isn't encrypted, so
use it only on a network you trust.

### Command line

```
python watchdcf.py --list-devices
python watchdcf.py bpc --device 8 --exclusive
python watchdcf.py msf --wav test.wav --seconds 120
python watchdcf.py --help
```

## Time zones

WatchDCF doesn't use the computer's time zone. It sends exactly what the real station would, and the watch
reads that according to its **home city**. So the home city must be right, or the watch will be hours off.
The page compares your time zone with the station and tells you what to set.

*Time to send* on the page has three settings:

- **Station's own time:** for a watch whose home city is in the station's area. Daylight saving is automatic.
- **My location:** your browser's time zone, daylight saving included.
- **Manual:** type a UTC offset such as `+8`, `-3:30` or `5:45`, and switch daylight saving on or off.

With the last two, set the watch's home city to the station's own (Berlin, London, Hong Kong, Tokyo, or
Denver for WWVB), with daylight saving off.

**No transmitter in your part of the world?**

1. If your time zone is in the table above, use that station and keep your own home city.
2. Otherwise use `jjy40`. It has the lowest frequency, so it's the easiest for a sound card, its
   modulation is deep, and Japan has no daylight saving to confuse the watch. Send your own time with
   *My location* on the page, or `--offset 7` (Bangkok) on the command line. Set the watch's home city to
   Tokyo and leave it there. World times on the watch will be off.

Don't count on receiving Japan time and then switching the home city back: one watch stayed an hour off.

Turn off the watch's automatic reception afterwards if a distant station could be picked up with the
wrong settings. Quartz drifts by up to about 15 seconds a month, so repeat this now and then.

## If the watch doesn't receive

- Charge the watch or change its battery first. Many watches don't receive when it is low, and the hands can
  slip. If the time is wrong by some minutes, line up the hands as in the watch's manual.
- The watch's home city must use the station you picked.
- Use a wire loop. Built-in laptop speakers didn't work in our one test (ASUS ROG Zephyrus G14), but the
  watch's battery may have been low, and other laptops may differ.
- Move the loop closer, and away from chargers and screens.
- Turn off sound enhancements and set the Windows volume to 100 %.
- MME and DirectSound outputs are resampled by Windows. Use WASAPI (exclusive) or WDM-KS.
- Raise the level, or try bridged output with the loop between tip and ring.

Connect only the loop. Don't wear headphones on this output: the signal is strong even though you can't
hear it. Keep the power low so the signal stays within centimetres, and follow your local radio rules.

## The browser version

The [quick version](https://scaledin.github.io/watchdcf/) makes the signal in the browser. It plays at the rate
your system's sound output runs at:

- **192 kHz:** it sends the station's real frequency, like the PC version, but through the system's mixer.
- **44.1 or 48 kHz**, which most phones use: too slow for a 60 kHz tone. It plays a lower one, such as 20 kHz,
  and relies on distortion in the audio hardware to leak a weak harmonic at 60 kHz. Clean hardware leaks very
  little, so this often fails. Every browser-only generator has this limit.

Browsers can't use NTP, so it works out the time from the web server's clock, typically to within a few
hundredths of a second. The page shows how closely.

## Development

```
pip install -r requirements.txt
python -m unittest discover tests
```

- `watchdcf.py`: time, protocols, signal generator, command line
- `webui.py`: local web server
- `ui/`: the page (`ui/kit/` holds shared styles and helpers, `ui/web/` the browser version's signal generator)
- `build_site.py`: builds the browser version, `docs/index.html`. Run it after changing `ui/`.

One test compares the browser version's signal with the Python one. It needs [Node.js](https://nodejs.org/) and is
skipped without it.

Time code references: Wikipedia on [DCF77](https://en.wikipedia.org/wiki/DCF77),
[MSF](https://en.wikipedia.org/wiki/Time_from_NPL_(MSF)),
[BPC](https://en.wikipedia.org/wiki/BPC_(time_signal)),
[JJY](https://en.wikipedia.org/wiki/JJY) and [WWVB](https://en.wikipedia.org/wiki/WWVB).

## Licence

[MIT](LICENSE)
