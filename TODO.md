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

- [P2] Figure out a way to accurately have authenticated sessions expire after a certain amount of time. As of now, it immediately refreshes when accessing auth required windows (such as the Mod Browser). This could be delegated to Supabase for better accuracy?
- [P3] Transfer most of the UI styling and icons to `theme/` so that it can be optionally changed (by mod devs) easier.
- [P4] Optional Audio Systems.
- [P4] Extend API to support creating custom UI.
- [P4] Improve dialogue boxes to support rendering text that must be grouped always.
- [P6] Make sure to bundle a modpack as sample content when installing offline.
- [P6] Maybe transfer some features into a new window: the `Sprite Editor`.
- [P6] Make some unit tests if possible.
- [P6] App auto-updater (probably possible by using GitHub as the download mirror).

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
- Make some procedural fireworks (particles).
- Make it snow (particles). This could be perfect as like a toggle in a new menu, for the mod.

## Important Fixes

None for now.

## Main Features

- [P4] Rename method conventions for `on_interact()` to instead be `on_collision()` to reflect properly what it means, and then generalize it to pass `BaseEntity` instead for better granular control. This could also work by simply adding collision detection to the base entity class.

## Mod Editor Improvements

- [P4] Fix the interactive cropping feature, since it kinda doesn't work that well (in specific cases, such as if the sprites in the sprite sheet don't share the same size).
- [P4] Clean up mod editor (such as moving the buttons to make it make sense). This is mostly for the animations config tab, since most of the data fields are clumped together.
- [P4] Add a resize feature for sprites.
- [P4] Add feature for supporting multiple hitboxes (custom types, where it can be used for checking collision in the API, and also support for having multiples of the same type, as a form of shape extension).
- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
