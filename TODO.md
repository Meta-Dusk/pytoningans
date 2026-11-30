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
- [P4] Add "Disable AI" toggle in entity context menu for living entities; which just makes them basically just stand still and not do anything.

### [P6] Immersive Conversations Modpack

- Add AI conversations for the pets (shared conversation to save performance).
- "Dumb Mode": disable AI, and leave only player interactions to it.

### [P3] Idler Modpack

- Find a better name for the modpack.
- Add a "Town Hall" where it represents as the house, where the pets can go in/out of.
- Add a score counter (for time passed), where optionally, it can upgrade the *town hall*.
- Add an affection meter for pets.

## Important Fixes

- [P2] Make sure to bundle a modpack as sample content when installing offline.
- [P2] Fix the `pack.json` modpack manifest, as it lacks fields.
- [P1.5] Fix issue with world overlays blocking mouse cursors from opening the taskbar when an application is maximized in the main monitor.

## Main Features

- [P3] Implement actual idler game mechanics (most likely via a modpack implementation).
- [P2] Add option in settings for manually updating the API.

## Mod Editor Improvements

- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder.
- [P4] Fix the interactive cropping feature, since it kinda doesn't work that well.
- [P4] Clean up mod editor (such as moving the buttons to make it make sense).
- [P4] Make the sprite viewer universal; wherein instead of having a separate manual animation frame viewer for the physics tab, just make it act like an overlay with toggles, and add a manual mode for to keep the functionality of it instead.
- [P1] Make the live view reset everytime the "expand" button gets toggled.
