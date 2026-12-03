# TODO (For App)

The stuff placed here may or may not be implemented immediately...
They're more of a reminder, compared to being an actual todo list.
I guess I'll organize these more, and add like a table of priority tags.

## Priority Matrix Tags

This would be corresponding matrix for the tags I'll be using.
`P1` would be the highest priority, since it'll take the least amount of effort,
and `P6` would be the least urgent, while also taking the most effort.
I'll be using them as a prefix: `[P#]`
I'll also let it have fractions like `[P1.5]` if the task is really urgent,
but around medium effort required.

| Urgency | Low Effort | High Effort |
| --- | --- | --- |
| **High** | P1 | P2 |
| **Medium** | P3 | P4 |
| **Low** | P5 | P6 |

## Planned Features

- [P3.5] Add animation triggers (to call the event attached to it).
- [P6] Maybe transfer some features into a new window: the `Sprite Editor`.
- [P6] Optional Audio Systems.
- [P6] Extend API to support creating custom UI.
- [P4] Improve dialogue boxes to support rendering text that must be grouped always.
- [P2] Make some procedural fireworks (particles).
- [P2] Make it snow (particles).
- [P6] Make some unit tests if possible.
- [P6] App auto-updater (probably possible by using GitHub as the download mirror).
- [P1.5] Add a "on_land" callback for entities.

### [P6] Immersive Conversations Modpack

- Add AI conversations for the pets (shared conversation to save performance).
- "Dumb Mode": disable AI, and leave only player interactions to it.

### [P4] Idler Modpack

- Find a better name for the modpack.
- Add a "Town Hall" where it represents as the house, where the pets can go in/out of.
- Add a score counter (for time passed), where optionally, it can upgrade the *town hall*.
- Add an affection meter for pets.

### [P2] Christmas Modpack

- Item: Presents (may contain coal, or a random item).
- Custom behavior for opening presents (entities may react towards what they get).

## Important Fixes

- [P4] Make sure to bundle a modpack as sample content when installing offline.
- [P2] Fix issue with world overlays blocking mouse cursors from opening the taskbar when an application is maximized in the main monitor.
- [P2] Optimize Supabase storage by deleting old modpack versions (prefer keeping latest versions only).
- [P4] Make items' `Used` state be repeatable when configured.
- [P1] Remove toggles for entities that don't have the following: `attack box`, `hold point` (like items).
- [P2] Fix OS window collisions, by ignoring if not visible (in front of a maximized window)

## Main Features

- [P3] Implement actual idler game mechanics (most likely via a modpack implementation).
- [P4] Add more physics, such as the a bounce capability.
- [P4] Add falling state.

## Mod Editor Improvements

- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
- [P4] Fix the interactive cropping feature, since it kinda doesn't work that well (in specific cases).
- [P4] Clean up mod editor (such as moving the buttons to make it make sense).
- [P4] Improve mod selector by no longer using just the QComboBox.
- [P4] Add a resize feature for sprites.
