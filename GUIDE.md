# How to set your watch with your PC

This guide is for Windows 10 and 11. You don't need to know programming.

## You need

- A radio-controlled watch or clock.
- A Windows PC with a headphone socket or a USB sound card. It should support **192 kHz**. Most newer ones do.
- About 1 metre of thin insulated wire and a headphone plug, or an old headphone cable.

## 1. Make the wire loop

Wind the wire into a small ring of a few turns, a little larger than the watch. Connect its two ends to the
headphone plug: one end to the tip, the other to the sleeve (the part nearest the cable).

A bare loop has almost no resistance, and some sound cards don't like that. Add a resistor of about 33 ohms
in line with the wire to protect the sound card.

**Never wear headphones on this output while it is sending.** The signal is strong even though you can't hear it.

**Can I use the laptop's speakers instead?** Maybe. In our one test, on an ASUS ROG Zephyrus G14, the watch
didn't receive anything from them. The watch's battery may have been low at the time, and other laptops may
differ, so it's worth a quick try, but the wire loop is the better choice.

## 2. Download WatchDCF

1. [Download the ZIP file](https://github.com/ScaleDIN/watchdcf/archive/refs/heads/main.zip).
2. Open your Downloads folder, right-click the file and choose **Extract All**.
3. Open the new folder until you see a file called **WatchDCF** (or **WatchDCF.bat**).

## 3. Start it

1. Double-click **WatchDCF**.
2. If Windows says "Windows protected your PC", choose **More info**, then **Run anyway**. Windows shows this for
   most small programs that it doesn't know.
3. If your PC doesn't have Python, it asks to download and install it. Press **Y**. Python is a free program from
   python.org that WatchDCF needs.
4. The first start takes about a minute to set up. Later starts are quick.
5. It asks if you also want to use your phone. Press **N**, or **Y** to get a link for your phone.
6. A page opens in your browser. Keep the black window open: closing it stops WatchDCF.

## 4. Choose the settings on the page

1. **Station:** the one for your time zone is already chosen. If you live far from every station, it chooses
   *Japan (JJY 40)*.
2. **Time:** read the line below the settings. It tells you which **home city** to set on your watch. Set it now.
3. **Sound output:** choose the output your loop is plugged into, from the **192 kHz** group.

## 5. Set the watch

**First, check the battery and the hands.** With a low battery, many watches don't receive at all, and the hands
can point to the wrong place. Charge a solar watch in bright light, or change the battery. Then check that the
hands are lined up. Your watch's manual says how, often under "home position" or "hand adjustment".

1. Put the watch on the loop.
2. Press **Start sending**.
3. Start a manual receive on the watch. Your watch's manual says how. It's often a long press on a button.
4. Wait up to 10 minutes. Don't move the watch.
5. Press **Stop** when the watch is set.

## It didn't work

| Problem | Try this |
|---|---|
| The watch finds no signal | Move it: on the loop, inside it, or turned a quarter. Keep it away from chargers and screens. |
| Still no signal | Set the Windows volume to 100 % and turn off sound enhancements for that output. |
| Still no signal | Try another output from the 192 kHz group, or try *Japan (JJY 40)* with *Time to send* on *My location*. |
| Still no signal | Charge the watch or change its battery. |
| The hands are wrong by some minutes | The hands may be out of line, even if the watch received the right time. Check the battery, then line up the hands as in the watch's manual. |
| The time is wrong by whole hours | The signal works. Check the watch's home city and daylight saving against the line in step 2 of the page. |
| There is no 192 kHz group | Your sound card is too slow. A USB sound card that supports 192 kHz fixes this. |
| "Python was not found" | Start **WatchDCF** again and press **Y**, or install Python from [python.org](https://www.python.org/downloads/). |

## Remove it

Delete the WatchDCF folder. If you don't need Python for anything else, remove it in Windows under
**Settings, Apps, Installed apps**.
