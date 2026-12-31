# 3C+ Bridge

Makes the four extra buttons on the **8BitDo Ultimate 3C+ Wireless** controller (L4, R4 and the two back paddles) work as separate buttons on Linux, with rumble.

> [!IMPORTANT]
> **Steam may support this controller by itself soon.** SDL, the controller library Steam uses, [added the Ultimate 3C+](https://github.com/libsdl-org/SDL/commit/32bf2920d2) on December 16, 2026, including the extra buttons and rumble over Bluetooth. As of December 30, 2026, Steam doesn't include it yet.
>
> - **You may only need this app for a while.** Once Steam has that support, the extra buttons and rumble should work in Steam without it. Profiles you can switch from the controller, desktop control and games outside Steam would still be reasons to use it.
> - **This app may need an update when that happens.** Until then, keep **Hide the plain 3C+ from Steam** turned on while you use it. Otherwise a newer Steam could read the controller directly as well, and see every press twice.
> - **To go back to plain Steam support,** uninstall the app, or turn that setting off and quit the app. Then restart Steam.

![3C+ Bridge showing a profile with custom buttons](docs/main.png)

Out of the box, Linux and Steam see the 3C+ as a basic Xbox-style controller, so the extra buttons can only copy other buttons. Over Bluetooth it does send all four separately, but Steam doesn't recognize them and rumble doesn't work. This app reads the controller over Bluetooth and presents it to your games as an Xbox Elite 2, a controller Steam already supports.

## What it does

- **Extra buttons:** L4, R4, PL and PR show up as four paddles you can bind in Steam or in the app.
- **Rumble** in the grips and triggers.
- **Profiles:** click any button on the outline to change what it sends: controller buttons, keyboard keys, mouse buttons, or a combination such as `Ctrl + C` or `LB + B`.
- **Desktop control:** a stick can move the mouse pointer or scroll. A ready-made desktop profile is included.
- **Switch from the controller:** hold **Home** and tap **LB** or **RB**.
- **Opens by itself** when the controller connects, and warns you when the battery is low.

![Choosing what a button sends](docs/bind.png)

## What you need

- An 8BitDo Ultimate 3C+ **Wireless**. The Xbox wired and Switch Bluetooth versions are different controllers and won't work.
- A 64-bit Intel or AMD computer with Bluetooth.
- A Linux distro from about 2022 or later (glibc 2.34+).

| System | Status |
|---|---|
| Ubuntu 26.04, KDE Plasma | Tested |
| Ubuntu 26.04, GNOME | Tested briefly |
| CachyOS, Arch, Bazzite, Fedora, others | Should work, not tested |
| SteamOS, desktop mode | Not tested |
| SteamOS, Game Mode | Not supported yet |

So far this has been tested with one controller on one computer. If you try it on something else, please [open an issue](https://github.com/vashdragon/8bitdo-3c-bridge-linux/issues) and say how it went. Include the version number, shown at the bottom of **Settings**.

## Install

1. Download `3c-bridge-<version>-x86_64.tar.gz` from the [Releases page](https://github.com/vashdragon/8bitdo-3c-bridge-linux/releases/latest).
2. Unpack it, open a terminal in the unpacked folder, and run:

   ```
   ./install.sh
   ```

3. Say yes when it offers to hide the plain 3C+ from Steam (recommended). Otherwise Steam lists the controller twice: the plain Bluetooth one and the one from this app.
4. Restart Steam, then open **3C+ Bridge** from your app menu.

The controller doesn't need to be on, or even paired, while you install.

It installs to your home folder and brings its own Python and Qt, so it doesn't change the ones on your system. The installer asks for `sudo` once, for the small rule that opens the app when the controller connects. You can say no and open the app yourself.

### Update

1. Quit the app: right-click its tray icon and choose **Quit**. The installer won't run while it's open.
2. Download and unpack the new version, then run its `install.sh`.

Your profiles and settings are kept.

## Connect the controller

1. Turn the controller off and slide the switch on the back to Bluetooth.
2. Press **Home**, then hold the pairing button for about 3 seconds until the light blinks fast.
3. Pair it in your system's Bluetooth settings.

If you've set button mappings on the controller itself (with the Square button), clear them first: hold the extra button and tap Square. A mapped button only sends its copy.

## Settings

Each one takes effect as soon as you click it.

| Setting | What it does |
|---|---|
| **Launch on startup** | Starts the app in the tray when you log in |
| **Launch on controller detection** | Starts it in the tray when the 3C+ connects over Bluetooth |
| **Close to tray** | The X button hides the window and the controller keeps working |
| **Hide the plain 3C+ from Steam** | Stops Steam from listing the controller twice. Restart Steam after changing it |

Hiding works by adding one setting to the way Steam starts. It covers Steam's menu entry, desktop icon and login entry if you have them, and the Flatpak version (not tested yet). Turning it off puts everything back.

## Good to know

- **Bluetooth only.** Over the 2.4G receiver the controller doesn't send the extra buttons, so the app ignores it there. The receiver keeps working as usual without the app.
- **While the plain 3C+ is hidden, Steam only sees it over Bluetooth when the app is running.** If the controller seems dead in Steam, check that the app is open.
- **Stick precision** is 255 steps per axis over Bluetooth, which is coarser than the receiver.
- **When the controller disconnects**, the virtual one disappears too, so games that pause on disconnect still do.
- **Game rules:** some games limit macros and remapping tools. Check before binding combinations in online games.

## If something doesn't work

| Problem | Try |
|---|---|
| Steam doesn't see the controller | Check that 3C+ Bridge is open (look in the tray), then restart Steam |
| The controller shows up twice in Steam | Turn on **Hide the plain 3C+ from Steam** in Settings, then restart Steam from its menu entry |
| Warning about virtual controllers during install | Install your distro's `steam-devices` package, then log out and back in |
| An extra button ignores its binding | Clear its Square mapping on the controller |
| No tray icon | Some GNOME systems have no tray. The app still works, but closing its window quits it |

### Error messages

If you're reporting a problem, include any error messages:

1. Quit the app from its tray icon.
2. Start it from a terminal, so its messages show up there:

   ```
   ~/.local/share/3c-bridge/runtime/bin/python3 -Es ~/.local/share/3c-bridge/app/3c-app.py
   ```

3. Repeat what went wrong, then copy what the terminal shows.

If the problem only happens when the controller launches the app, use `journalctl --user -u 3c-bridge` instead. That shows the messages from those launches.

## Uninstall

```
~/.local/share/3c-bridge/uninstall.sh
```

It asks before deleting your profiles, and undoes the change to how Steam starts. If you had the plain 3C+ hidden, restart Steam to see the controller there again.

## How it works

A small background program reads the controller with [python-evdev](https://github.com/gvalkov/python-evdev), applies the active profile, and creates a virtual controller, keyboard and mouse through Linux's `uinput`. Rumble goes back over Bluetooth using the vibration report that the controller lists for itself. The window is a separate program written with PyQt6, so a slow window can't delay your inputs. The app doesn't go online or collect anything.

| Path | What it is |
|---|---|
| `app/3c-bridge.py` | Reads the controller and sends the result |
| `app/3c-app.py` | Window and tray icon |
| `app/bridge_profiles.py` | Button names, default profiles, profile file |
| `app/bridge_settings.py` | Settings |
| `app/bridge_steam.py` | Hides the plain controller from Steam |
| `app/test_bridge.py` | Tests. No controller needed, and safe to run while the app is open |
| `build.sh` | Builds the download, including Python and Qt |

To run it from source on Ubuntu, install the `python3-pyqt6` and `python3-evdev` packages, then run `python3 app/3c-app.py`.

## License and credits

3C+ Bridge is released under the [GPL-3.0](LICENSE).

The download includes [Python](https://www.python.org) ([python-build-standalone](https://github.com/astral-sh/python-build-standalone)), [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) (GPL-3.0), [Qt 6](https://www.qt.io) (LGPL-3.0) and [evdev](https://github.com/gvalkov/python-evdev) (BSD-3-Clause). Exact versions are in `build.sh` and `packaging/requirements.txt`.

The code was written with Claude, Anthropic's AI assistant, and tested on real hardware by the author.

This is an unofficial project. It isn't made or endorsed by 8BitDo, Microsoft or Valve, and their product names belong to them.
