# Desktop Window Physics

One of the main features of PyToNingans is the **real-time desktop environment collision system**.
To put it simply, characters have the ability to physically interact with the windows you have open
in your desktop. This behavior is toggleable in the settings as well.

Below are some expected behaviors:

=== "Window Interactions"
    - **Entity Damage**: You can allow entities to attack windows when they collide with them, and even how they interact.
    - **The Physics**: Toggleable global setting that makes entities physically interact with windows, by blocking them, and letting them walk on them, etc.

---

## How Window Collision Works

PyToNingans interfaces directly with the native Windows desktop manager via the **Win32 API** (`user32.dll`):

1. **Window Enumeration**: The engine queries visible top-level windows on the screen (e.g., text editors, web browsers, file explorers).
2. **Hit-Testing**: The engine retrieves window rectangles (`GetWindowRect`) while filtering out minimized windows, transparent overlays, and fullscreen desktop workers.
3. **Platform Recognition**: When an entity falls onto the top edge of a window frame, the physics solver converts the window boundary into a temporary solid platform.

```mermaid
flowchart TD
    Entity[Falling Entity] --> Test{Hit-Testing Desktop Window?}
    Test -->|Above Window Top Border| Land[Land on Window Frame]
    Land --> Walk[Walk across Window Title Bar]
    Test -->|Window Moved or Closed| Fall[Gravity Takes Over & Entity Falls]
    Fall --> Ground["Land on Desktop Taskbar / Monitor Bottom"]
```

---

## Configuring Window Physics

You can configure physics behavior dynamically in the **Settings** dialog under the **Combat** tab:

* **Enable Desktop Window Physics**: Check to allow characters to stand and walk on non-maximized application windows.
* **Window Collision Mode**: Choose between *Accurate* (window hitboxes clip dynamically to visible unoccluded regions) and *Unoccluded Only* (skip occluded windows for collision).
* **Enable Taskbar Physics**: Enabled by default; entities resting near or intersecting the OS taskbar are supported and receive an upward bump when pushed by taskbar changes.
* **Solid & Bouncy Structures**: Structures configured with `solid_collision` act as world obstacles. By default they are wall-climbable, which can be toggled per mod via `allow_wall_climb`.
* **Avoid Spawning Over Open Windows** *(Control Panel → Spawn tab)*: Prevents characters from appearing directly over your active work windows, prioritizing unobstructed desktop regions.

> At high object densities, entity repulsion and solid collision broad-phase checks automatically scale via `SpatialHashGrid` when **Smart Hardware Acceleration** engages (configured in **Settings → Graphics**).

---

## Rolling Physics & Hitbox Shapes

Entities, items, and structures can opt into rolling motion and shaped hitboxes:

* **Rolling Motion**: Enable `can_roll` and tune `slipperiness` (`0.0`–`1.0`) to give balls and round objects realistic rolling momentum. The `ROLLING` state uses a decaying timer so rolling transitions smoothly to `IDLE` instead of flickering.
* **Elliptical / Circular Hitboxes**: Individual hitboxes can use `HitboxShapeKind.ELLIPSE` in addition to `HitboxShapeKind.RECT`, letting rounded objects roll and collide naturally.

---

## Drag Tilt, Rotated Hitboxes & Fall Threshold

* **Grab-Point Drag Tilt**: When `rotate_on_drag` is enabled, dragging an entity tilts it dynamically based on where you grabbed it, up to `drag_rotation_angle` degrees.
* **Rotated Hitboxes (OBB)**: Enable `rotate_hitboxes` (and optionally `rotate_flying_hitboxes`) to orient collision shapes with the entity's visual rotation using Oriented Bounding Box (OBB) collision checks.
* **Minimum Fall Distance**: `min_fall_distance` (default `32` px) sets the vertical drop threshold required before living entities enter the falling state, preventing brief steps or bumps from flickering animations.

---

## Time Control

Pause, single-step, or scale simulation speed from the **Control Panel** (**Live Controls** tab) or via the **Developer Console**:

* **Pause / Resume**: Freezes or resumes simulation ticks (also available from the Control Panel status strip).
* **Step Frame**: Advances the simulation by a single frame while paused.
* **Speed Multiplier**: Adjusts simulation speed from `0.25x` to `2.0x` in the UI (or `0.1x`–`3.0x` with the `timescale` console command).
