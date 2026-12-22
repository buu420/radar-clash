# Linux (Steam Proton)

Use Accessibility Mod Manager for Linux to install or update to Radar Clash 0.1.1. Start your screen reader, then press **Play** in Steam. The manager configures Proton and adds the speech bridges. The manual Windows ZIP alone cannot provide Linux speech.

## How the mod runs

The Ultimate ASI Loader's `dinput8.dll` beside the game loads `scripts/CollectionAccess.asi`. The ASI starts the bundled Python 3.12 inside the game process and runs `mvcfc_access.native_host.run` on a worker thread. There is no separate Python process, so Proton only has to load the loader. Wine has its own `dinput8`, so the game needs the override `dinput8=n,b`. The Accessibility Mod Manager for Linux sets it.

## Speech

Prism connects to Orca, Speech Dispatcher and Spiel through two files per bridge. The manager puts a Windows placeholder DLL beside `prism.dll` and makes the Linux library available through `WINEDLLPATH`.

Left to itself, Prism 0.18.3 picks its Orca bridge when Orca, or a screen reader that answers as Orca such as Linda, is running. Otherwise it ranks OneCore, SAPI and UIA above Speech Dispatcher. Wine provides those; they can accept text that no Linux user hears.

On Windows, Prism chooses the speech provider. Under Wine or Proton, Radar Clash tries Orca, then Speech Dispatcher, then Spiel. If none starts, `CollectionAccess/native-access.log` reports that no bridge is available. The next announcement tries again. The log records the first bridge that starts.

If a provider starts but fails to speak, Radar Clash can keep retrying it instead of switching to another working provider. If you hear nothing, check the provider named in the log and restart your screen reader and the game. If the problem persists, report your screen reader, Proton version, and the bridge named in the log.

## Mod manager

The manager adapts the 0.1.1 Amethyst package for Proton using the speech bridges for Prism 0.18.3. The 0.1.0 release shipped Prism 0.16.7 and is incompatible with those bridges.

## Tested

| Check | Result |
| --- | --- |
| `tests/test_speech.py` on Linux with a fake prism.dll: Wine uses a bridge, never the best choice; Windows keeps Prism's choice | pass |
| 2026-12-21, Steam Deck in Gaming Mode, Proton 11.0, Linda as the screen reader: the 0.1.0 Amethyst ZIP with this `win32.py` and Prism 0.18.3, installed with the mod manager's own code | menus heard; the log says `Wine detected: speech uses Prism's Linux bridge Orca.` |
| Matches, distance beep, hotkeys, Orca itself, Speech Dispatcher and Spiel on Linux | Awaiting live testing |
