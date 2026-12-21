# Radar Clash

Radar Clash adds screen reader access to Marvel vs. Capcom Fighting Collection: Arcade Classics. The 0.1.0 beta supports English menu labels on Windows x64, Steam build 18370838.

## Install

Close the game before installing, updating, or removing the mod. In Amethyst Accessibility Mod Manager, select **Radar Clash** under **Marvel vs. Capcom Fighting Collection: Arcade Classics** and choose **Install**. Use Amethyst for updates and removal if it manages your install.

For a manual install, download `RadarClash-0.1.0-Windows.zip` from the [0.1.0 release](https://github.com/buu420/radar-clash/releases/tag/v0.1.0). In your Steam Library, open the game's **Manage** menu and choose **Browse local files**. Extract the ZIP and copy `dinput8.dll`, `scripts`, and `CollectionAccess` next to `MarvelVsCapcomFightingCollection.exe`. Merge folders if Windows asks. Keep a backup of `dinput8.dll` if another mod supplied it. An existing revision 7 test install can be updated in the same folder.

Start NVDA and press **Play** in Steam. Radar Clash starts with the game. Both packages include the Python and Prism runtimes.

On Linux (Steam with Proton), install with the Accessibility Mod Manager for Linux, which adds Prism's Linux bridges; the mod then speaks through Orca or Speech Dispatcher. This is not yet tested in the game. See [Linux support](docs/linux.md).

## What it reads

The reader uses the collection's menu state and message files. It reads the main menu, the game and mode pickers, Options, Museum, Fighter Awards, and the Online Play menus for matchmaking, lobby setup, and leaderboards. Museum reads the gallery's item numbers and the music player's track names. Options and the game settings menus read the highlighted setting and value.

During offline play, the pause reader follows the main list and its Marquee Card, Move List, keyboard and controller settings, Display & Sound Settings, Training Menu, and Versus Menu. As you scroll the Move List, it reads the first visible move with its command, conditions, and shortcut when shown. Press Shift+F8 to read the full visible list. Directions use forward and back relative to the fighter. Use the game's own controls to navigate. Select **Offline Play** to use combat cues.

| Key | Action |
| --- | --- |
| F5 | Track Player 1 or Player 2 for side and gauge information |
| F6 | Toggle the 800 Hz distance beep |
| F7 | Read the visible combat status when available |
| Ctrl+F7 | Toggle automatic health speech |
| F8 | Repeat the current prompt or highlight |
| Shift+F8 | Read the available options on the current menu |
| Ctrl+F8 | Toggle automatic menu speech |
| F9 | Toggle automatic side announcements |

In The Punisher, the reader says “Go right” or “Go left” once for each flashing GO arrow. Press F8 to repeat the current cue, including the brief gap between flashes. Some sections use the camera and scenery to show progress and display no GO arrow.

All seven games have direct offline state readers. The fighters provide side, distance, visible health, and visible super gauge when their match state is available. The character pickers announce the highlighted character, team slot, and the control mode or speed when the game displays those prompts. Marvel vs. Capcom reads the Special Partner result. Marvel vs. Capcom 2 reads the highlighted assist and its category. The Punisher reports the selected player's HUD and uses the displayed enemy target for its distance cue. Menus, loss of focus, replays, and online play stop combat cues. The new menus and selection routes still need individual live checks.

## Testing and removal

To try The Punisher's GO cue, clear the opening fight in Stage 1 and wait a few seconds in the next area. Listen for “Go right” and press F8 while the arrow is flashing. Live NVDA testing of these cues is pending.

When reporting a problem, include the game, mode, steps you took, and what you heard. `CollectionAccess\native-access.log` records startup and the screen reader connection. A fresh launch should record `Radar Clash 0.1.0` and your speech backend.

To remove a manual install, close the game and remove `scripts\CollectionAccess.asi` and the `CollectionAccess` folder. Remove `dinput8.dll` if you installed it for Radar Clash, or restore your backed-up copy if you replaced one. Keep the loader if another mod still uses it.

## Build

The [native build instructions](https://github.com/buu420/radar-clash/blob/v0.1.0/native/README.md) cover building `CollectionAccess.asi` and assembling the ZIP payload.

## License

Radar Clash is licensed under GPLv3. The distance tone uses the audio design from Fighting Chance, Z Sense, and Echo Stone. The ZIP includes notices for [Prism 0.18.3](https://github.com/ethindp/prism/tree/v0.18.3), [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/tag/v9.7.4), and [Python](https://www.python.org/downloads/release/python-31210/) in `CollectionAccess\licenses`.
