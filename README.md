# WatchDCF

Set a radio-controlled watch or clock from your computer's sound card, wherever you are.

WatchDCF gets the time from the internet, builds the same time code a longwave station sends,
and plays it as a 40 to 77.5 kHz carrier into a loop of wire next to the watch.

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
been confirmed on a watch yet.

## What you need

- A computer with Python 3.10 or newer. It has been used on Windows 11.
- A sound output that really runs at 192 kHz. 96 kHz is enough for `jjy40` only.
- A loop of wire connected to that output, right next to the watch. Don't short the output: check
  what load your sound card can drive, and add a series resistor if in doubt.

## Start

```
pip install -r requirements.txt
python webui.py
```

On Windows, use `py` if `python` opens the Microsoft Store. The page opens at http://127.0.0.1:8768/:

1. Pick the station for your watch's home time zone.
2. Pick a sound output listed under **192 kHz**.
3. Press **Start sending**, then start a manual receive on the watch.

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

## If the watch doesn't receive

- The watch's home city must use the station you picked.
- Move the loop closer, and away from chargers and screens.
- Turn off sound enhancements and set the Windows volume to 100 %.
- MME and DirectSound outputs are resampled by Windows. Use WASAPI (exclusive) or WDM-KS.
- Raise the level, or try bridged output with the loop between tip and ring.

Connect only the loop. Don't wear headphones on this output: the signal is strong even though you can't
hear it. Keep the power low so the signal stays within centimetres, and follow your local radio rules.

## Why not just a web page?

Browser-only generators have to work with ordinary phone and laptop audio, which often runs at 44.1 or
48 kHz. That can't produce a 60 kHz tone, so they play a lower one, such as 20 kHz, and rely on distortion
in the audio hardware to leak a weak 60 kHz harmonic. Clean hardware leaks very little. WatchDCF plays
the real carrier frequency instead.

## Development

```
pip install -r requirements.txt
python -m unittest discover tests
```

- `watchdcf.py`: time, protocols, signal generator, command line
- `webui.py`: local web server
- `ui/`: the page (`ui/kit/` holds shared styles and helpers)

Time code references: Wikipedia on [DCF77](https://en.wikipedia.org/wiki/DCF77),
[MSF](https://en.wikipedia.org/wiki/Time_from_NPL_(MSF)),
[BPC](https://en.wikipedia.org/wiki/BPC_(time_signal)),
[JJY](https://en.wikipedia.org/wiki/JJY) and [WWVB](https://en.wikipedia.org/wiki/WWVB).
