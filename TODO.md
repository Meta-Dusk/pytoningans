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

- [P2] Add ruleset protection for the `stable` branch.
- [P4] Optional Audio Systems.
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
- [ ] Custom behavior for opening presents (entities may react towards what they get).
- [ ] Make some procedural fireworks (particles).
- [ ] Make it snow (particles). This could be perfect as like a toggle in a new menu, for the mod.

## Important Fixes

- [P2] When deleting an entity from its context menu, it does delete, but with an error: `QGraphicsItem::ungrabMouse: cannot ungrab mouse without scene`
- [P1] Remove the `target_pos` attribute in the base entity class, as only living entities tend to pathfind. Just move this in the `Entity` class instead.

## Main Features

- [P4] Add feature to add/remove from modpacks (like transferring mods from being standalone to an existing modpack, or remove a mod from the modpack, then convert it to standalone).
- [P4] Add callback for "when in attack range" as opposed to simply checking `on_collision()`.
- [P4] Add back an `on_interact()` method for checking social interactions (which are triggered when in attack range).
- [P4] Add additional seeking behavior options, such as how close to the object the entity must be.

## Mod Editor Improvements

- [P4] Add feature to handle modpack controller (the script for it), such as adding, removing, or opening it.
- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
