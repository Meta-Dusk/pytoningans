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

- [x] If optimized enough, then attempt making fluid simulations that would be able to interact with physics objects and such.
- [x] Make a custom menu, settings, and such for managing the particles and such!
- [x] Stabilize fluid SPH pressure (normalize by density / Endoh-accurate scaling & substepping) to eliminate "popcorn" particle jumping.
- [x] Eliminate redundant fluid neighbor checks (cache Pass 1 neighbor pairs / 5-cell half-neighborhood traversal + spatial-grid cursor/brush queries).
- [x] Upgrade fluid appearance & sizing: sharp `0.5x` smooth Metaball, true nearest-neighbor Pixel/Voxel Liquid renderer with configurable block scale, and larger particle sizes (up to `32px`).
- [ ] Support multiple simultaneous fluid types (per-particle fluid type/material so different fluids like Water, Slime, and Lava can coexist and interact).
- [ ] Expand entity-fluid interactions (allow mod scripts/entities to react to specific fluid types, swim/float/burn/bounce, or actively manipulate fluid particles).

## Important Fixes

- [P2] Organize the `tests/` folder! If possible, place them in intuitive modules, that would accurately describe what tests are contained there.
- [P2] If possible, improve the content of the tests to have type checking, and follow the same coding procedures with the rest of the project (such as putting type-only imports under the `TYPE_CHECKING` if block).
- [P2] Refactor the `solver.py` script to be more modular, and avoid having deep nesting levels (keep it around ~4 max).

## Main Features

None for now.

## Mod Editor Improvements

None for now.
