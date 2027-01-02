"""
PyToNingans Modding API Reference
=================================
Open the 'mods' folder as a workspace in VS Code for full autocompletion, type hinting, and documentation.
This package is strictly decoupled from engine internals and Qt dependencies so that it functions seamlessly
in any standalone development environment or IDE.

Modular Package Structure:
- `api.types`: Coordinates, primitives, geometry protocols, and state enums.
- `api.components`: Entity and structure component system base classes and protocols.
- `api.protocol`: Structural subtyping interfaces for entities, structures, managers, worlds, and particles.
- `api.behaviors`: Base hook classes for writing custom entity and structure AI in `behavior.py`.
- `api.modpack`: Shared modpack controller base class and context menu actions.
- `api.ui`: Qt-free protocols for floating mod windows, HUD overlays, and Mod Settings panels.
"""
from __future__ import annotations

__version__: str = "0.18.0"

from .protocol.core import (
    IAudioManager,
    IEntityManager,
    IModInfo
)

from .protocol.particle import (
    IParticle,
    IAnimatedParticle,
    IParticleManager,
    IParticleEmitter,
    ParticleConfigDTO,
    ParticleEmitterConfigDTO,
    ParticlePresets,
    DotShape,
    SquareShape,
    RingShape,
    GlowCircleShape,
    ProceduralShape,
)

from .protocol.entity import (
    IBaseEntity,
    IEntity,
    IItem,
    IStructure,
    is_base_entity,
    is_entity,
    is_item,
    is_structure,
)

from .types import (
    Pos2D,
    Rect2D,
    SeekTarget,
    IRect,
    Colors,
    IColor,
    ColorType,
    ITexture,
    IGraphicsItem,
    ResolvableTexture,
    EntityType,
    EntityState,
    StructureState,
    ItemState,
    BehaviorType,
    InteractionType,
    HitboxType,
    HitboxShapeKind,
    AttackType,
    DeathAnimation,
    ModSoundEvent,
    ModId,
    OptionalOnHitWindowCallback,
    OptionalOnHitEntityCallback,
    OptionalOnExpireCallback,
    OptionalOnParticleSpawnEmitterCallback,
    OptionalOnParticleExpireEmitterCallback
)

from .components import (
    IComponent,
    BaseComponent,
    ITeleportationComponent,
)

from .protocol.core import IWorld

from .behaviors import (
    BaseEntityBehavior,
    BaseStructureBehavior,
    BaseItemBehavior,
    BaseBehavior,
)

from .modpack import (
    BaseModPack,
    ModPackConfig,
    ModPackType,
    PackMenuAction,
)

from .sandbox import (
    SANDBOX_PRESETS,
    ISandboxSimulation,
    SandboxContactDTO,
    SandboxEmitterInfo,
    SandboxMaterialDTO,
    SandboxMaterialPhase,
    SandboxPresetId,
    SandboxRenderMode,
    SandboxSampleDTO,
    SandboxToolMode,
    get_sandbox_preset,
)

from .tags import TagContext

from .ui import (
    HUDAnchor,
    SwatchStyle,
    IUIWidget,
    IUILabel,
    IUIButton,
    IUISwatchButton,
    IUICheckbox,
    IUISlider,
    IUIProgressBar,
    IUITextInput,
    IUINumberInput,
    IUIDropdown,
    IUIContainer,
    IUICollapsibleSection,
    ICustomWindow,
    ICustomHUD,
    IUIManager,
)

__all__ = [
    "__version__",

    # Core Types and Geometry
    "Pos2D",
    "Rect2D",
    "SeekTarget",
    "IRect",
    
    # Color Types
    "Colors",
    "IColor",
    "ColorType",
    
    # Graphical Types
    "ITexture",
    "IGraphicsItem",
    "ResolvableTexture",
    "DotShape",
    "SquareShape",
    "RingShape",
    "GlowCircleShape",
    "ProceduralShape",
    
    # Enums
    "EntityType",
    "EntityState",
    "StructureState",
    "ItemState",
    "BehaviorType",
    "InteractionType",
    "HitboxType",
    "HitboxShapeKind",
    "AttackType",
    "DeathAnimation",
    "ModSoundEvent",
    "ModId",
    
    # Callback Types
    "OptionalOnHitWindowCallback",
    "OptionalOnHitEntityCallback",
    "OptionalOnExpireCallback",
    "OptionalOnParticleSpawnEmitterCallback",
    "OptionalOnParticleExpireEmitterCallback",
    
    # Components
    "IComponent",
    "BaseComponent",
    "ITeleportationComponent",
    
    # Engine, and World
    "IAudioManager",
    "IModInfo",
    "IEntityManager",
    "IWorld",
    
    # Particle Protocols
    "IParticle",
    "IAnimatedParticle",
    "IParticleManager",
    "IParticleEmitter",
    "ParticleConfigDTO",
    "ParticleEmitterConfigDTO",
    "ParticlePresets",
    
    # Entity Protocols & Type Guards
    "IBaseEntity",
    "IEntity",
    "IStructure",
    "IItem",
    "is_base_entity",
    "is_entity",
    "is_structure",
    "is_item",
    
    # Behavior Base Classes
    "BaseEntityBehavior",
    "BaseStructureBehavior",
    "BaseItemBehavior",
    "BaseBehavior",

    # Modpacks & Tags
    "BaseModPack",
    "ModPackConfig",
    "ModPackType",
    "PackMenuAction",
    "TagContext",

    # Sandbox Simulation
    "SANDBOX_PRESETS",
    "ISandboxSimulation",
    "SandboxContactDTO",
    "SandboxEmitterInfo",
    "SandboxMaterialDTO",
    "SandboxMaterialPhase",
    "SandboxPresetId",
    "SandboxRenderMode",
    "SandboxSampleDTO",
    "SandboxToolMode",
    "get_sandbox_preset",

    # Custom UI
    "HUDAnchor",
    "SwatchStyle",
    "IUIWidget",
    "IUILabel",
    "IUIButton",
    "IUISwatchButton",
    "IUICheckbox",
    "IUISlider",
    "IUIProgressBar",
    "IUITextInput",
    "IUINumberInput",
    "IUIDropdown",
    "IUIContainer",
    "IUICollapsibleSection",
    "ICustomWindow",
    "ICustomHUD",
    "IUIManager",
]
