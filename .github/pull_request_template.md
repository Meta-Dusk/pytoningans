## Summary

<!-- Briefly describe what this PR changes and why. -->

## Related Issue

<!-- Link the issue this PR resolves (e.g., Fixes #12). -->
Fixes #

## Type of Change

- [ ] Bug fix (non-breaking change that fixes an issue)
- [ ] New feature (non-breaking change that adds functionality)
- [ ] Breaking change (fix or feature that changes existing behavior or modding contracts)
- [ ] Modding API / Protocol update (`core/api/`)
- [ ] UI / Theme update (`ui/`)
- [ ] Documentation update (`docs/`)
- [ ] Build / Tooling update (`src/tools/`, `installer/`, `pyproject.toml`)

## Verification Checklist

- [ ] My branch is based on **`stable`** and targets **`experimental`** (or **`stable`** when merging `experimental`).
- [ ] Core simulation, physics, AI, and mod-loading logic (`core/`) remain decoupled from PySide6 UI widgets (`ui/`).
- [ ] New data models and contracts follow project typing conventions (`@dataclass(frozen=True, slots=True)`, `StrEnum`, `typing.Protocol`, `if TYPE_CHECKING:`).
- [ ] The app launches cleanly (`uv run pytoningans`) and existing tests pass if available.
- [ ] Documentation is updated and `uv run mkdocs build --strict` passes without warnings (if public APIs, settings, or modding workflows changed).
- [ ] Mod sandboxing and static inspection guarantees are preserved (if touching `core/mod_manager/`).

## Screenshots / Recordings (if applicable)

<!-- Attach screenshots or screen recordings for UI, particle, or desktop physics changes. -->
