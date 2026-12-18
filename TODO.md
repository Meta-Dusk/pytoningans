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

- [P4] Make sure to bundle a modpack as sample content when installing offline.
- [P6] Maybe transfer some features into a new window: the `Sprite Editor`.
- [P6] Optional Audio Systems.
- [P6] Extend API to support creating custom UI.
- [P4] Improve dialogue boxes to support rendering text that must be grouped always.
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

- [P4] Make the `Used` state of Items be repeatable when configured. The current system just lets items be "used" once, so this behavior should be configurable.

## Main Features

- [P2] Add feature for programmatically spawning floating text (such as the damage text) but with the ability to pass in custom text. This would be perfect for simple impromptu UI indicators, for when you don't need an actual menu for your mods yet.
- [P3] Implement actual idler game mechanics (most likely via a modpack implementation).
- [P4] Add more physics, such as the a bounce capability.
- [P4] Add toggleable feature for entities getting affected by raising taskbar.
- [P4] Rework flinging physics to inherit mouse cursor velocity on fling (since flinging entities really fast doesn't really show the accumulated velocity).
- [P4] Try adding an animation lock for when you want to manually override to play a specific animation (since the falling state would repeatedly call the falling animation), or just add a new parameter in `say()` to allow overriding animations.
- [P4] Rename method conventions for `on_interact()` to instead be `on_collision()` to reflect properly what it means, and then generalize it to pass `BaseEntity` instead for better granular control. This could also work by simply adding collision detection to the base entity class.

## Mod Editor Improvements

- [P2] Rework mod selection, since saving a mod changes its title, and the text in the combo box gets way too cluttered when editing modpacks, or if there are a lot of mods. A better approach would be to use the same mod selector present in the **Mod Manager Hub**, or just show **Mod Manager Hub** window, indicating the modder to select a mod to edit from there.
- [P4] Fix the interactive cropping feature, since it kinda doesn't work that well (in specific cases, such as if the sprites in the sprite sheet don't share the same size).
- [P4] Clean up mod editor (such as moving the buttons to make it make sense). This is mostly for the animations config tab, since most of the data fields are clumped together.
- [P4] Add a resize feature for sprites.
- [P4] Add feature for supporting multiple hitboxes (custom types, where it can be used for checking collision in the API, and also support for having multiples of the same type, as a form of shape extension).
- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
