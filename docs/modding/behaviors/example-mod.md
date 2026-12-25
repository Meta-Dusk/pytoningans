# Example Mod Behavior Scripts

First, open the :material-window-open: **Mod Editor** by clicking the
:material-button-cursor: `Manage Mods` button in the :material-window-open:**Control Panel**.

Then, you can either double-click a mod, or click the :material-button-cursor: `Edit Selected`
action button to the right. Once you have the :material-window-open: **Mod Editor** open, you
can then open the collapsible section :material-tab: `Behavior Options`
and click :material-button-cursor: `Create Custom AI` to create a starting script that you can edit.

You can then open it with the :material-button-cursor: `Open in VS Code` button.
All entities can have custom behavior, but for this example, it'll show the living entity counterpart.
For items, you'd expect an :material-tab: `Item Custom Behavior` collapsible section instead,
and the same goes for `Structures`.

![Behavior AI Options](../../assets/images/pyto_behavior_ai_options.png)

_Note: Screenshot from an earlier UI layout — pending updated capture._

---

## Starting Script

```python
from api import BaseEntityBehavior, IEntity

class Behavior(BaseEntityBehavior):
    def on_spawn(self, entity: IEntity) -> None:
        pass

    def on_update(self, entity: IEntity, dt: int) -> None:
        pass

    def on_decision_tick(self, entity: IEntity) -> bool:
        # Return True to override default engine movement/AI
        return False
```

!!! info
    The script at first, would contain this. There's documentation inside the scripts themselves,
    and also in the :simple-github: GitHub repo, so you can just check those out.
    As for the following examples I'll be showing, will be assuming that you've at least read them.

---

## Example Collision & Item Interactions

```python
from api import BaseEntityBehavior, IBaseEntity, IEntity, IItem

class MiguBehavior(BaseEntityBehavior):
    def on_collision(self, entity: IEntity, other: IBaseEntity) -> bool:
        if not isinstance(other, IItem) or entity.held_item is not None:
            return False
        entity.say(
            f"<g>φ(゜▽゜*)♪</g> My {other.display_name} now!",
            duration_ms=2000
        )
        other.pick_up(entity)
        return True
```

!!! info
    The unified `on_collision()` hook triggers whenever **any** of an entity's active hitboxes
    (primary `"body"` or custom-tagged extra hitboxes such as `"hoop"` or `"shield"`) overlaps
    another living entity, item, or structure. Returning `True` marks the collision as handled
    (and suppresses default item pickup/use logic).

!!! tip
    Notice the
    ```python
    # In `entity.say()`
    "<g>φ(゜▽゜*)♪</g> ...",
    ...
    ```
    in the dialogue string? Wrapping kaomoji or short phrases in
    ```text
    <g>...</g>
    ```
    or
    ```text
    <nobr>...</nobr>
    ```
    prevents speech bubbles from splitting them across lines.

---

## Example Mouse Cursor Interactions

```python
import math
from api import BaseEntityBehavior, IEntity

class TetoBehavior(BaseEntityBehavior):
    def __init__(self) -> None:
        super().__init__()
        self._catch_cooldown_ms: int = 0
        self._follow_cooldown_ms: int = 0
    
    def _chase_cursor(self, entity: IEntity) -> None:
        entity.say(
            "I'm going to catch you >:)", duration_ms=2000
        )
        entity.follow_cursor(min_distance=20.0)
        self._follow_cooldown_ms = 4000
    
    def on_spawn(self, entity: IEntity) -> None:
        self._chase_cursor(entity)

    def on_update(self, entity: IEntity, dt: int) -> None:
        if self._catch_cooldown_ms > 0:
            self._catch_cooldown_ms -= dt
            return

        if self._follow_cooldown_ms > 0:
            self._follow_cooldown_ms -= dt

        if self._catch_cooldown_ms <= 0 and self._follow_cooldown_ms <= 0:
            self._chase_cursor(entity)

        if entity.is_cursor_grabbed or not entity.is_following_cursor:
            return

        cx, cy = entity.get_cursor_pos()
        dist: float = math.hypot(
            cx - (entity.x() + entity.width() / 2),
            cy - (entity.y() + entity.height() / 2)
        )
        if dist < 40:
            entity.follow_cursor(False)
            entity.grab_cursor(duration_ms=3000)
            entity.say(
                "Got your cursor! >:)",
                duration_ms=2000
            )
            entity.jump()
            self._catch_cooldown_ms = 4000

    def on_cursor_released(self, entity: IEntity) -> None:
        self._follow_cooldown_ms = 4000
```

!!! info
    The example shown above, is for an entity that will attempt to take hold of your cursor
    once it gets close enough. There's also a cooldown so that the entity also drops it
    after taking the cursor, making sure to not soft-lock the user. During the cooldown,
    the entity will simply use the default behavior, wherein it'll just move around as usual.

---

## Spawning Entities and `custom_data`

Use the auto-generated `mods.py` enums for autocomplete when spawning entities, and pass arbitrary
runtime metadata through `custom_data` (code-only, separate from :material-code-json: **JSON** `tags`):

```python
from api import BaseEntityBehavior, IEntity, Pos2D
from mods import StandaloneMods

class SpawnerBehavior(BaseEntityBehavior):
    def on_spawn(self, entity: IEntity) -> None:
        if entity.world is None:
            return
        entity.world.entity_manager.spawn_entity(
            StandaloneMods.JUST_TETO,
            pos=Pos2D(entity.x() + 64, entity.y()),
            target_world=entity.world,
            instance_name="Sidekick",
            fade_in=True,
            custom_data={"owner_id": entity.identification, "level": 1},
        )
```

---

## Physics, Bouncing, and Layering

Non-bouncy entities trigger `on_land()`, while bouncy entities trigger `on_bounce()` on each rebound
and `on_settle()` once they come to rest. You can also trigger bounces manually or bring an entity
to the front of the visual stacking order:

```python
from api import BaseEntityBehavior, IEntity, Pos2D

class BouncyBehavior(BaseEntityBehavior):
    def on_flung(self, entity: IEntity, velocity: Pos2D) -> None:
        entity.bring_to_front()

    def on_land(self, entity: IEntity) -> None:
        # Fired for non-bouncy, non-flying entities when landing
        pass

    def on_bounce(self, entity: IEntity) -> None:
        entity.say("<g>(づ｡◕‿‿◕｡)づ</g> Boing!", duration_ms=1000)

    def on_settle(self, entity: IEntity) -> None:
        # Fired once a bouncy entity finishes bouncing and rests
        pass

    def launch(self, entity: IEntity) -> None:
        entity.bounce(18.0, velocity_x=4.0, restitution=0.8)
```

---

## Animation Overrides, Locks, and Frame Triggers

Each mod's auto-generated `animations.py` provides `Animations`, `Triggers`, and `Hitboxes` enums:

```python
from api import BaseEntityBehavior, IEntity
from animations import Animations, Triggers

class EmoteBehavior(BaseEntityBehavior):
    def on_spawn(self, entity: IEntity) -> None:
        entity.bind_animation_trigger(
            Triggers.SPARKLE,
            lambda e=entity: e.spawn_floating_text("✨", color="#ffe066"),
        )
        entity.play_animation(Animations.WAVE, lock=True, duration_ms=1500)

    def on_animation_trigger(
        self, entity: IEntity, trigger: str, animation: str, frame: int
    ) -> None:
        if trigger == Triggers.SPARKLE:
            entity.unlock_animation()
```

---

## Compound, and Tagged Hitboxes

Additional hitboxes configured in the Mod Editor can belong to `"body"` / `"attack"` compound
shapes or custom named tags exposed via `Hitboxes`:

```python
from api import BaseEntityBehavior, IBaseEntity, IEntity
from animations import Hitboxes

class ShieldBehavior(BaseEntityBehavior):
    def on_collision(self, entity: IEntity, other: IBaseEntity) -> bool:
        pairs = entity.get_colliding_hitbox_tags(other)
        if entity.check_hitbox_collision(other, my_tag=Hitboxes.SHIELD, other_tag=Hitboxes.ATTACK):
            entity.spawn_floating_text("BLOCKED!", color="#74c0fc")
            return True
        return bool(pairs) and False
```

---

## Custom Floating Text

Spawn customizable pop-up text above an entity or at any world scene position:

```python
from api import Pos2D

entity.spawn_floating_text(
    "CRIT!",
    color="#ff6b6b",
    rise_distance=52.0,
    random_drift_x=18.0,
    duration_ms=1200,
)

if entity.world is not None:
    entity.world.spawn_floating_text(
        "+10 XP",
        Pos2D(entity.x(), entity.y() - 24),
        color="#69db7c",
        drift_x=10.0,
    )
```

---

## Custom UI (Windows, HUDs, and Mod Settings)

Create themed floating windows, lightweight anchored HUD overlays, or register sections inside
**Control Panel → Mod Settings** without importing :simple-qt: `Qt`:

```python
from api import BaseEntityBehavior, HUDAnchor, IEntity

class CounterBehavior(BaseEntityBehavior):
    def on_spawn(self, entity: IEntity) -> None:
        if entity.world is None:
            return
        hud = entity.world.ui.create_hud(anchor=HUDAnchor.TOP_LEFT, owner=entity)
        lbl = hud.add_label("Clicks: 0", bold=True)
        hud.show()

        win = entity.world.ui.create_window("Companion Tools", owner=entity)
        win.add_button("Jump", on_click=entity.jump)
        win.show()

        entity.world.ui.register_mod_panel(
            entity.mod_manager.current_mod_folder if entity.mod_manager else "my_mod",
            "Companion Settings",
            lambda ui: ui.add_button("Reset Counter", on_click=lambda: lbl.set_text("Clicks: 0")),
            owner=entity,
        )
```

---

## AI Range Interactions (`on_interact`)

`on_interact()` is hooked directly into the AI's `attack_range` decision checks so you can react
to or override `InteractionType.SOCIALIZING`, `ATTACKING`, and `RETALIATING` without polling
every tick:

```python
from api import BaseEntityBehavior, IEntity, InteractionType

class FriendlyBehavior(BaseEntityBehavior):
    def on_interact(
        self, entity: IEntity, other: IEntity, interaction_type: InteractionType
    ) -> bool:
        if interaction_type == InteractionType.SOCIALIZING:
            entity.say(f"Hey {other.display_name}!", duration_ms=1500)
            return True  # Skip default INTERACT state
        return False
```

---

## Generalized Seeking (`seek` & `on_seek`)

Seeking aligns effective compound `"body"` hitbox centers automatically, and supports optional
`offset`, `stop_distance`, `follow`, and `on_arrived` callbacks for any entity, item, structure,
or `Pos2D`:

```python
from api import BaseEntityBehavior, IEntity, Pos2D, SeekTarget

class FetchBehavior(BaseEntityBehavior):
    def on_seek(self, entity: IEntity):
        nearby_items = entity.get_nearby_entities(radius=400, include_items=True)
        for obj in nearby_items:
            if obj.has_tag("toy"):
                return SeekTarget(
                    target=obj,
                    offset=Pos2D(0, 0),
                    stop_distance=0.0,  # Align hitbox centers to trigger pickup
                )
        return None
```

---

## Full AI Override & Decision Interval (`ai_override`)

When running a minigame or scripted sequence where an entity shouldn't wander off or enter idle
mode on its own, enable `entity.ai_override` and optionally shorten `ai_decision_interval_ms`
(default `2500` ms, minimum `100` ms). You can also chain follow-up actions with
`entity.say(..., animation=..., on_finished=...)`:

```python
from api import BaseEntityBehavior, IEntity

class ActivePlayerBehavior(BaseEntityBehavior):
    def on_spawn(self, entity: IEntity) -> None:
        entity.ai_override = True
        entity.ai_decision_interval_ms = 250
        entity.say(
            "Game on!",
            duration_ms=1200,
            on_finished=entity.jump,
        )
```
