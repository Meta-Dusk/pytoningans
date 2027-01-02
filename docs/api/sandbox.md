# 2D Sandbox Simulation API

The Sandbox Simulation API (`world.sandbox`) exposes the per-world 2D multi-material particle
engine supporting **Liquids**, granular **Powders**, static **Solids** (with greedy-meshed entity
collision hitboxes), and buoyant decaying **Gases** — accelerated on OpenGL 4.3 Compute GPUs with
automatic CPU fallback.

## Quick Example

```python
from api import SandboxPresetId, SandboxRenderMode, SandboxToolMode

def setup_sandbox(world) -> None:
    sb = world.sandbox
    sb.set_render_mode(SandboxRenderMode.PIXEL)
    sb.set_interaction_flags(material_reactions=True, sandbox_hazards=True)
    sb.apply_preset(SandboxPresetId.WATER)
    sb.spawn_burst(320.0, 180.0, count=48, radius=32.0)
    sb.set_active_tool(SandboxToolMode.POUR)
```

---

::: pytoningans.core.api.ISandboxSimulation

::: pytoningans.core.api.SandboxMaterialDTO

::: pytoningans.core.api.SandboxMaterialPhase

::: pytoningans.core.api.SandboxRenderMode

::: pytoningans.core.api.SandboxToolMode

::: pytoningans.core.api.SandboxPresetId

::: pytoningans.core.api.SandboxEmitterInfo

::: pytoningans.core.api.SandboxSampleDTO

::: pytoningans.core.api.SandboxContactDTO

::: pytoningans.core.api.get_sandbox_preset
