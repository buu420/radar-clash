# Linux (Steam Proton)

Radar Clash is a Windows mod. This page records what Proton needs and what has been checked.

## How the mod runs

The Ultimate ASI Loader's `dinput8.dll` beside the game loads `scripts/CollectionAccess.asi`. The ASI starts the bundled Python 3.12 inside the game process and runs `mvcfc_access.native_host.run` on a worker thread. There is no separate Python process, so Proton only has to load the loader. Wine has its own `dinput8`, so the game needs the override `dinput8=n,b`. The Accessibility Mod Manager for Linux sets it.

## Speech

Prism has Linux bridges for Orca, Speech Dispatcher and Spiel: a small Windows placeholder DLL beside `prism.dll` and a Linux library that Wine finds through `WINEDLLPATH`. The mod manager supplies both. The Windows ZIP does not include them, so a manual install under Proton stays silent.

Left to itself, Prism 0.18.3 picks its Orca bridge when Orca, or a screen reader that answers as Orca such as Linda, is running. Otherwise it ranks OneCore, SAPI and UIA above Speech Dispatcher. Wine provides those; they can accept text that no Linux user hears.

`Speech` in `mvcfc_access/win32.py` checks whether it runs under Wine (`ntdll` exports `wine_get_version`). On Windows nothing changes: Prism chooses as before. Under Wine it asks only for Orca, then Speech Dispatcher, then Spiel. It never settles for a silent backend. If none starts, `native-access.log` says `Wine detected: no Prism Linux bridge (Orca, Speech Dispatcher, Spiel) is available yet; retrying.` and every later announcement tries again. When a bridge starts the log says `Wine detected: speech uses Prism's Linux bridge Orca.` (or the bridge used).

## Mod manager

The manager converts the Windows package for Proton itself. For the 0.1.0 Amethyst ZIP it stops at `CollectionAccess/prism.dll`: the bridges it supplies belong to Prism 0.18.3, and 0.1.0 ships Prism 0.16.7. This branch pins Prism 0.18.3. The C functions the mod uses exist unchanged in 0.18.3.

## Tested

| Check | Result |
| --- | --- |
| `tests/test_speech.py` on Linux with a fake prism.dll: Wine uses a bridge, never the best choice; Windows keeps Prism's choice | pass |
| 2026-12-21, Steam Deck in Gaming Mode, Proton 11.0, Linda as the screen reader: the 0.1.0 Amethyst ZIP with this `win32.py` and Prism 0.18.3, installed with the mod manager's own code | menus heard; the log says `Wine detected: speech uses Prism's Linux bridge Orca.` |
| Matches, the distance beep, hotkeys, Orca itself, Speech Dispatcher | not yet |
