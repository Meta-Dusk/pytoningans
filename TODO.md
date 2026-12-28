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

- [P4] Make some unit tests if possible.
- [P4] Implement some sort of "benchmark" feature, for optionally testing the user's system for maximizing performance.
- [P4] Add "hard limits" for specific entity-type counts. Put in the settings.
- [P4] Make sure to bundle a modpack as sample content when installing offline. This could just easily be done by simply including specified GitHub repos to be downloaded (mods specifically) in the installer.
- [P4] Optional Audio Systems. Make as optimized as possible!
- [P4] Make a website just for hosting the downloads (this will be the alternative for downloading the app, but its download link will just use GitHub as the download mirror). This website will contain a much more stylized approach on showcasing the app (for people who don't want to use GitHub).
- [P6] Make a GitHub banner for the repo.
- [P6] Maybe transfer some features into a new window: the `Sprite Editor`.

### [P6] Immersive Conversations Modpack

- [ ] Add AI conversations for the pets (shared conversation to save performance).
- [ ] "Dumb Mode": disable AI, and leave only player interactions to it.

### [P4] Idler Modpack

- [ ] Find a better name for the modpack.
- [ ] Add a "Town Hall" where it represents as the house, where the pets can go in/out of.
- [ ] Add a score counter (for time passed), where optionally, it can upgrade the *town hall*.
- [ ] Add an affection meter for pets.

### [P4] Fluid Simulation Modpack

- [ ] If optimized enough, then attempt making fluid simulations that would be able to interact with physics objects and such.
- [ ] Make a custom menu, settings, and such for managing the particles and such!

## Important Fixes

- [P2] When opening menus that require a bit of loading, a small (almost unnoticeable) popup appears, only be to immediately closed. A better way to show loading progress, would just to reuse the loading widget for opening such menus.

## Main Features

- [P1] When right-clicking the exit button of any title bar, it should show an optional "shut down" extra button as well (UX improvement).
- [P4] Add a built-in help guide/documentation in the app for ease of access, and just add a link to the documentation hosted in the GitHub pages one as well.
- [P4] Rework the dialog editor, to be more intuitive, such as in the window detection section for custom dialog, the app could potentially provide known aliases for programs (while making sure to prioritize privacy and security). Additionally also make editing dialog text feel native (like support for custom keybinds, such as a keybind for making a text selection to be tagged as "grouped", which is just surrounding it with 'g' tags).

## Mod Editor Improvements

- [P6] Add method to combine multiple sprite sheets, to lessen burden on the modder (this could be in the new sprite editor window if ever implemented).
