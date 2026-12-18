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
- [P2] Fix OS window collisions, by ignoring if not visible (in front of a maximized window).
- [P2] Fix flying entities not getting flung correctly (flung velocity only uses horizontal values, instead of also moving them vertically).
- [P2] Manual API update doesn't work in packaged app (most probably because it's not built for it). Fix could be uploading the API to Supabase.
- [P2] Fix stuttering whenever the mod list gets loaded (it should probably only load the list once per app startup, and have an optional refresh button).
- [P2] Make sure to always render particles in front of all entities.
- [P2] Mod pack global variables aren't really accessible by its sub mods.
- [P2] Fix the import error when importing specific API modules such as `api.protocol` in custom behavior scripts (importing just `api` works).

## Main Features

- [P3] Implement actual idler game mechanics (most likely via a modpack implementation).
- [P4] Add more physics, such as the a bounce capability.
- [P4] Add toggleable feature for entities getting affected by raising taskbar.
- [P2] Update `spawn_entity()` method in the `IEntityManager` to be a lot easier to use, by also auto-generating mod name fields and such (better way would be to have multiple enum classes for each modpack, and standalone ones are just in one).
- [P4] Rework flinging physics to inherit mouse cursor velocity on fling (since flinging entities really fast doesn't really show the accumulated velocity).
- [P4] Try adding an animation lock for when you want to manually override to play a specific animation (since the falling state would repeatedly call the falling animation), or just add a new parameter in `say()` to allow overriding animations.
- [P1] Add new developer option in settings for opening the modding folder directly in VS Code.
- [P4] Rename conventions for `on_interact()` to instead be `on_collision()` to reflect properly what it means, and then generalize it to pass `BaseEntity` instead for better granular control. This could also work by simply adding collision detection to the base entity class.

## Mod Editor Improvements

- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
- [P4] Fix the interactive cropping feature, since it kinda doesn't work that well (in specific cases).
- [P4] Clean up mod editor (such as moving the buttons to make it make sense).
- [P4] Add a resize feature for sprites.
- [P4] Add feature for supporting multiple hitboxes (custom types, where it can be used for checking collision in the API, and also support for having multiples of the same type, as a form of shape extension).
- [P1] Add an arbitrary data field for entities (like a type of `dict[str, Any]`, wherein you can have the modpack controller add custom data there instead, and then be accessed in the entities' behavior scripts).
- [P2] Make the bounciness physics attribute be controllable with a value (like a float), instead of a bool.
- [P2] Add a physics attribute: "solid collision" as opposed to the default "soft collision", which could be useful for structures.
