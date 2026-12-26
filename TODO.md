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

- [P4] Make a website just for hosting the downloads (this will be the alternative for downloading the app, but its download link will just use GitHub as the download mirror). This website will contain a much more stylized approach on showcasing the app (for people who don't want to use GitHub).
- [P4] Optional Audio Systems.
- [P6] Make a GitHub banner for the repo.
- [P6] Make sure to bundle a modpack as sample content when installing offline.
- [P6] Maybe transfer some features into a new window: the `Sprite Editor`.
- [P6] Make some unit tests if possible.

### [P6] Immersive Conversations Modpack

- [ ] Add AI conversations for the pets (shared conversation to save performance).
- [ ] "Dumb Mode": disable AI, and leave only player interactions to it.

### [P4] Idler Modpack

- [ ] Find a better name for the modpack.
- [ ] Add a "Town Hall" where it represents as the house, where the pets can go in/out of.
- [ ] Add a score counter (for time passed), where optionally, it can upgrade the *town hall*.
- [ ] Add an affection meter for pets.

## Important Fixes

None for now.

## Main Features

- [P2] Optimize everything! Only if there are stuff that can be further optimized.
- [P2] Automate building process, to automatically build stable releases (via GitHub actions).
- [P2] Add a way for checking optional dependencies (such as if a modpack uses another modpack's capabilities, but is not required). Also include required dependencies check, for mods/modpacks that require other mods. Make sure to also show this in the Mod Browser (visually).
- [P4] Update the basketball modpack, to support adding its own custom behavior (so that the scripts regarding letting entities play basketball, aren't required to be implemented separately). This could also mean that the modpack capabilities must be updated, to support custom behavior integrations for other mods, by handling these interaction in the modpack itself, and just providing an interface for other modders to use if they want to add compatibility.
- [P4] Try making a way to make a collection of mods/modpacks, which will serve as a generic collection, that serves as an experience (similar to how Minecraft does it, with their modpacks, but since that term is different in this app, it'll be called as a "mod collection" instead).

## Mod Editor Improvements

- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
