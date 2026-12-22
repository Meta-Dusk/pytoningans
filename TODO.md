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

- [P2] Rework the method for procedurally generating shapes for particles. Instead of passing a tuple, make it a dataclass instead, so that it'll be self-documenting (since as of now, forcing the modder to read what to put in the tuple, without any type hints or safety, is a bit backwards).
- [P2] Rework the Mod Editor window; transfer all categories to the right panel instead, and only keep the sprite preview in the left.
- [P2] Rework admin approval, making each released version (such as updates) are required to be approved again, even after the initial approval for first publishing it.
- [P2] Rework all UI elements, by making sure default widgets, such as focusable elements be able to support the usual "tab -> enter" navigation (since by default, it doesn't). Make sure to also add visual changes for focused elements (since by default, it only shows a faint broken outline).
- [P4] Optional Audio Systems.
- [P6] Add the ability to control time (like slowing down the tick speed).
- [P6] Make a GitHub banner for the repo.
- [P6] Make sure to bundle a modpack as sample content when installing offline.
- [P6] Maybe transfer some features into a new window: the `Sprite Editor`.
- [P6] Make some unit tests if possible.
- [P6] App auto-updater (probably possible by using GitHub as the download mirror).

### [P6] Immersive Conversations Modpack

- [ ] Add AI conversations for the pets (shared conversation to save performance).
- [ ] "Dumb Mode": disable AI, and leave only player interactions to it.

### [P4] Idler Modpack

- [ ] Find a better name for the modpack.
- [ ] Add a "Town Hall" where it represents as the house, where the pets can go in/out of.
- [ ] Add a score counter (for time passed), where optionally, it can upgrade the *town hall*.
- [ ] Add an affection meter for pets.

### [P2] Christmas Modpack

- [x] Item: Presents (may contain coal, or a random item).
- [x] Custom behavior for opening presents (entities may react towards what they get).
- [x] Make some procedural fireworks (particles).
- [x] Make it snow (particles). This could be perfect as like a toggle in a new menu, for the mod.
- [x] BUG: Fireworks explosions aren't centered on the explosion epicenter. A solution to this, could be by adding a toggle for spawning particles centered, when spawned via other particles, such as emitters.

## Important Fixes

None for now.

## Main Features

- [P2] Add a notification widget in the toolbar that shows errors and such, that the user might miss, if they don't check the logs. This could be like a simple indicator, that can be expanded into a new window for better logging (such as optionally viewing the log itself).

## Mod Editor Improvements

- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
