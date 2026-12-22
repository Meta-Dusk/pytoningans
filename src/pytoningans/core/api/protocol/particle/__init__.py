from .particle import IParticle
from .animated_particle import IAnimatedParticle
from .particle_manager import IParticleManager
from .particle_emitter import IParticleEmitter
from .particle_configs import ParticleEmitterConfigDTO, ParticleConfigDTO
from .particle_presets import ParticlePresets
from .shapes import (
    DotShape,
    GlowCircleShape,
    ProceduralShape,
    RingShape,
    SquareShape,
)

__all__ = [
    # Abstract Particle System Classes
    "IParticle",
    "IAnimatedParticle",
    "IParticleManager",
    "IParticleEmitter",
    
    # Particle Configs
    "ParticleEmitterConfigDTO",
    "ParticleConfigDTO",

    # Procedural Shape Descriptors
    "DotShape",
    "SquareShape",
    "RingShape",
    "GlowCircleShape",
    "ProceduralShape",
    
    # Particle System Wrappers
    "ParticlePresets"
]
