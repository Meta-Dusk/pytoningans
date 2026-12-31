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

- [P6] Make a GitHub banner for the repo.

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

- [P2] Update all method signatures to be accurate to the library auto-complete (such as for all PySide6 override methods, like `closeEvent()` being `def closeEvent(self, event: QCloseEvent) -> None`).
- [P2] Update all method signatures or accurate type hints for all variables! Such as avoiding using `Any` when possible.
- [P1] Resize the settings menu to instead inherit the best dimensions of the profile tab (since the current size is too long vertically).
- [P2] Add a loading indicator for when switching between theme modes (light/dark mode switch), since it stops the entire app during the theme swap process. Possible fixes could also include making it asynch while also showing a simple loading screen (or like add a new loading widget, which is just a ring loading indicator, with notifications for what it's loading).
- [P1] When opening the app (with maximize performance mode), the app still hangs during the auth checks. Could be that there are hidden sync calls.

## Main Features

- [P1] Make the Mod Editor window to expand the live sprite viewer automatically whenever the window is maximized.
- [P2] Update the benchmark feature to stress-test a lot more (such as 1000 entities, and particles), so that it can also test the GPU-acceleration feature, if it actually lessens the load.
- [P2] Update the system stats floating window setting, to also support a verbose version, wherein it will show all the relevant system stats (not just FPS). This could include the TPS for entities, a count for all the different entities, etc.
- [P2] Update all text tags (the ones that uses a separator for displaying information, such as with '|' in the Mod Selector widget), to instead avoid using purely text only separators, and use a pill-looking widget design, similar to the rest of the app.
- [P2] Further optimize the particle system, such as if having multiple instances of the particle manager (where it doesn't even have unique attributes), just make it a singelton or something.

## Mod Editor Improvements

None for now.
