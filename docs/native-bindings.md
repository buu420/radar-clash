# Radar Clash bindings for Steam build 18370838

The ASI starts during the game's normal DirectInput initialization. It loads the bundled interpreter and Prism in the game process. The runtime has no screen capture, image matching, text recognition, or separate executable.

The Python host checks the executable hash before reading state. The addresses below are relative to the executable's image base. The reads follow active game objects and reject unsupported states or transitions.

| Surface | Source of the visible state |
| --- | --- |
| Collection menus and dialogs | The active `sUnit` UI objects supply screen and focus values. The English message table comes from `nativeDX11x64/arc/pc/msg.arc`. |
| Data collection notice | `uUiGDPR` setup (`0x83150`) binds message IDs 899 and 900. Its update (`0x82E30`) advances scroll position, enables the visible choices, and updates the focus. |
| Offline game and mode | `aTitle` dispatch (`0x3D510`) enters the offline selector and keeps scene 4 through the game handoff. `sArea` supplies the started `aGame`; the emulation flags confirm the selected local mode. |
| Pause menu and settings | `uUiPause` builds the item list at `0xA0B00`, changes the highlight at `0xA2160`, and attaches each child at `+0x2B0` from the update at `0xA1370`. Child renderers supply their own cursors and values. The menu and emulation flags suspend combat output. |
| Museum and Fighter Awards | `uUiMuseum` dispatches Gallery and Music at `0x94C50`. The soundtrack renderer at `0xAEB20` uses the visible row and scroll offset to select a catalog track. `uUiAward` updates the focused card at `0x75FF0`; `0x76640` and `0x76920` bind the challenge and play-stat text. |
| Online Play | `uUiNetMenu` builds its branch list at `0x97060`. The reader follows the active child for matchmaking options, Custom Match, and leaderboard menus. |
| Five CPS2 games and The Punisher | Board initialization at `0xF7F10` and `0xF7D00` binds the current 68000 work RAM. The reader checks the board, selected game, and work RAM pointer before decoding the displayed state. Marvel Super Heroes' 68000 chooser at `0x8ED0` writes a zero roster marker while the side can move its highlight, and writes one when the selection commits. |
| The Punisher GO arrow | In both 68000 variants, the active object with handler `0x08EB26` in the `FFF068` pool draws the horizontal GO sign. Its direction and blink phase describe the rendered arrow. The host speaks once per sequence and clears the cue when gameplay state expires. |
| Marvel vs. Capcom 2 | The roster reader uses the renderer's character and assist highlights for joined sides. The fight reader follows the two current point actors and the HUD values. |

To validate a session, start the game through Steam, navigate Offline Play with the game's controls, and check each menu, character picker, pause, and visible HUD against what the screen reader announces. The startup log records whether Prism accepted speech. Audible playback and combat behavior need live checks.
