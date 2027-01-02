"""Mod management package handling mod assets, configuration, behaviors, and modpacks."""

from __future__ import annotations

from .manager import ModManager
from ..config_schema import CURRENT_CONFIG_VERSION
from .cache import CacheKey

from .config_io import (
    generate_mods_enum,
    normalize_frame_triggers,
    normalize_hitbox_shape,
    resolve_animation_name,
)
from ..api.modpack import (
    ModPackType,
    catalog_entity_type_to_pack_type,
    get_pack_type_display,
    normalize_pack_type,
    pack_type_to_catalog_entity_type,
)
from .discovery import (
    IGNORED_MOD_FOLDERS,
    is_mod_static,
    get_mod_type_display,
    get_available_mods_with_type,
    get_detailed_mod_list,
    get_available_packs,
    order_pack_dirs_by_dependencies,
    clear_mod_meta_disk_cache,
    invalidate_mod_list_cache,
    resolve_mod_path,
    ResolvedModPath,
    scan_pack_sub_mods,
    ModEntryInfo,
)

from .modpack import (
    LoadedPackScript,
    ModPack,
    ModPackRegistry,
    PackScriptResult,
    build_pack_script_boilerplate,
    create_pack_script,
    get_pack_script_path,
    has_pack_script,
    load_pack_manifest,
    remove_pack_script,
    sync_pack_manifest,
)

from .api_sync import (
    sync_mods_api,
    get_local_api_version,
)

from .archive import (
    ArchiveResult,
    export_mod_or_pack_to_zip,
    extract_mod_or_pack_from_zip,
)

from .authorship import (
    AccountLinkResult,
    LocalAuthorInfo,
    attach_verified_account,
    is_valid_account_uuid,
    read_local_author_info,
)

from .security import (
    SecurityRiskLevel,
    SecurityIssue,
    SecurityReport,
    scan_python_file,
    scan_mod_or_pack,
)

from .transfer import (
    ModOperationResult,
    ModTransferResult,
    add_mod_to_pack,
    remove_mod_from_pack,
    delete_mod_or_pack,
)

from .dependencies import (
    DependencyCheckItem,
    DependencyReport,
    DependencyResolutionSnapshot,
    DependencySpec,
    DependencyStatus,
    InstalledModVersion,
    VersionConstraint,
    evaluate_dependencies,
    invalidate_dependency_cache,
    normalize_dependency_list,
    parse_dependency_spec,
    parse_version_tuple,
    resolve_dependency_states,
)

from .versioning import (
    ModCompatibility,
    PackCompatibility,
    get_mod_compatibility,
    get_pack_compatibility,
    parse_semver,
)

from .upgrader import (
    ForceUpgradeBatchResult,
    ForceUpgradeItemResult,
    force_upgrade_all_outdated,
    force_upgrade_mod,
    force_upgrade_pack,
)

from .collections import (
    COLLECTIONS_SCHEMA_VERSION,
    CollectionApplyMode,
    CollectionApplyResult,
    CollectionItemStatus,
    CollectionStatusReport,
    ModCollection,
    ModCollectionManager,
)

from .sprite_ops import (
    MAX_CELL_PADDING_PX,
    MAX_SPRITE_SHEET_DIM,
    CellAlignment,
    CombineLayoutMode,
    CombineRowMapping,
    CombineSheetResult,
    CombineSheetSpec,
    CombineSourceSheet,
    SheetTransformResult,
    combine_sprite_sheets,
    pad_or_crop_cells,
    save_sheet_image,
    scale_sheet_image,
    transform_sheet_cells,
    trim_and_normalize_cells,
)

from .pixel_ops import (
    MAX_BRUSH_SIZE,
    BrushShape,
    DrawTool,
    PixelBrushSpec,
    bresenham_points,
    draw_line_shape,
    draw_rect_shape,
    flood_fill,
    get_cell_rect,
    paint_brush_stamp,
    paint_stroke,
    replace_color,
    sample_pixel,
)

__all__ = [
    # Core
    "ModManager",
    "CURRENT_CONFIG_VERSION",
    "CacheKey",
    
    # Discovery
    "IGNORED_MOD_FOLDERS",
    "is_mod_static",
    "get_mod_type_display",
    "get_available_mods_with_type",
    "get_detailed_mod_list",
    "get_available_packs",
    "clear_mod_meta_disk_cache",
    "invalidate_mod_list_cache",
    "resolve_mod_path",
    "ResolvedModPath",
    "scan_pack_sub_mods",
    "ModEntryInfo",
    "generate_mods_enum",
    "normalize_frame_triggers",
    "normalize_hitbox_shape",
    "resolve_animation_name",

    # Dependencies
    "DependencyCheckItem",
    "DependencyReport",
    "DependencyResolutionSnapshot",
    "DependencySpec",
    "DependencyStatus",
    "InstalledModVersion",
    "VersionConstraint",
    "evaluate_dependencies",
    "invalidate_dependency_cache",
    "normalize_dependency_list",
    "parse_dependency_spec",
    "parse_version_tuple",
    "resolve_dependency_states",
    
    # Modpacks
    "LoadedPackScript",
    "ModPack",
    "ModPackRegistry",
    "PackScriptResult",
    "build_pack_script_boilerplate",
    "create_pack_script",
    "get_pack_script_path",
    "has_pack_script",
    "load_pack_manifest",
    "remove_pack_script",
    "sync_pack_manifest",
    "sync_mods_api",
    "get_local_api_version",
    
    # Archive
    "ArchiveResult",
    "export_mod_or_pack_to_zip",
    "extract_mod_or_pack_from_zip",

    # Verified Authorship Linking
    "AccountLinkResult",
    "LocalAuthorInfo",
    "attach_verified_account",
    "is_valid_account_uuid",
    "read_local_author_info",

    # Pack Types & Ordering
    "ModPackType",
    "normalize_pack_type",
    "get_pack_type_display",
    "pack_type_to_catalog_entity_type",
    "catalog_entity_type_to_pack_type",
    "order_pack_dirs_by_dependencies",
    
    # Security
    "SecurityRiskLevel",
    "SecurityIssue",
    "SecurityReport",
    "scan_python_file",
    "scan_mod_or_pack",

    # Transfer & Deletion
    "ModOperationResult",
    "ModTransferResult",
    "add_mod_to_pack",
    "remove_mod_from_pack",
    "delete_mod_or_pack",

    # Versioning
    "ModCompatibility",
    "PackCompatibility",
    "get_mod_compatibility",
    "get_pack_compatibility",
    "parse_semver",

    # Force Upgrade
    "ForceUpgradeItemResult",
    "ForceUpgradeBatchResult",
    "force_upgrade_mod",
    "force_upgrade_pack",
    "force_upgrade_all_outdated",

    # Collections
    "COLLECTIONS_SCHEMA_VERSION",
    "CollectionApplyMode",
    "CollectionApplyResult",
    "CollectionItemStatus",
    "CollectionStatusReport",
    "ModCollection",
    "ModCollectionManager",

    # Sprite Sheet Operations
    "MAX_CELL_PADDING_PX",
    "MAX_SPRITE_SHEET_DIM",
    "CellAlignment",
    "CombineLayoutMode",
    "CombineRowMapping",
    "CombineSheetResult",
    "CombineSheetSpec",
    "CombineSourceSheet",
    "SheetTransformResult",
    "combine_sprite_sheets",
    "pad_or_crop_cells",
    "save_sheet_image",
    "scale_sheet_image",
    "transform_sheet_cells",
    "trim_and_normalize_cells",

    # Pixel Operations
    "MAX_BRUSH_SIZE",
    "BrushShape",
    "DrawTool",
    "PixelBrushSpec",
    "bresenham_points",
    "draw_line_shape",
    "draw_rect_shape",
    "flood_fill",
    "get_cell_rect",
    "paint_brush_stamp",
    "paint_stroke",
    "replace_color",
    "sample_pixel",
]
