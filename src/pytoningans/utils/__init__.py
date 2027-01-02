from .assets import (
    get_discord_icon,
    get_github_icon,
    get_google_icon,
    get_main_icon
)

from .avatar import (
    get_avatar_cache_dir,
    AvatarLabel
)

from .cache import (
    CacheStorageStats,
    clear_app_caches,
    get_cache_storage_stats,
)

from .format import formatted_size

from .paths import (
    is_compiled,
    get_base_path,
    get_asset_path,
    get_mods_directory,
    get_settings_path,
    get_collections_path,
    get_logs_directory,
    get_offline_docs_directory,
    get_screenshots_directory,
    get_thumbnail_cache_directory,
    get_updates_cache_directory,
    get_mod_preview_cache_directory,
    get_mod_meta_cache_path,
    get_theme_qss_cache_path,
    get_startup_catalog_cache_path,
    _DEFAULT_APP_VERSION,
    get_app_version,
)

from .screenshot import (
    ScreenshotResult,
    capture_window_screenshot,
)

from .workers import (
    AsyncTaskWorker,
    run_async_task,
    run_fire_and_forget,
    track_worker,
    wait_for_active_workers,
)

from .event_filters import (
    StrictClickWheelFilter
)

from .app_restart import (
    RESTART_EXIT_CODE,
    handle_post_exit_restart,
    request_application_quit,
    restart_application,
)
from .script_launcher import (
    open_folder_in_vscode,
    open_script_in_editor,
    resolve_vscode_executable,
)
from .seasonal import (
    SeasonalEvent,
    get_active_seasonal_event,
    is_festive_season,
    resolve_seasonal_asset_path,
)

__all__ = [
    # Assets
    "get_discord_icon",
    "get_github_icon",
    "get_google_icon",
    "get_main_icon",
    
    # Avatar
    "get_avatar_cache_dir",
    "AvatarLabel",

    # Cache
    "CacheStorageStats",
    "clear_app_caches",
    "get_cache_storage_stats",
    
    # Format
    "formatted_size",
    
    # Paths
    "is_compiled",
    "get_base_path",
    "get_asset_path",
    "get_mods_directory",
    "get_settings_path",
    "get_collections_path",
    "get_logs_directory",
    "get_offline_docs_directory",
    "get_screenshots_directory",
    "get_thumbnail_cache_directory",
    "get_updates_cache_directory",
    "get_mod_preview_cache_directory",
    "get_mod_meta_cache_path",
    "get_theme_qss_cache_path",
    "get_startup_catalog_cache_path",
    "_DEFAULT_APP_VERSION",
    "get_app_version",

    # Screenshots
    "ScreenshotResult",
    "capture_window_screenshot",

    # Workers
    "AsyncTaskWorker",
    "run_async_task",
    "run_fire_and_forget",
    "track_worker",
    "wait_for_active_workers",
    
    # Event Filters
    "StrictClickWheelFilter",

    # Script Launching
    "open_folder_in_vscode",
    "open_script_in_editor",
    "resolve_vscode_executable",
    "RESTART_EXIT_CODE",
    "handle_post_exit_restart",
    "request_application_quit",
    "restart_application",

    # Seasonal Events
    "SeasonalEvent",
    "get_active_seasonal_event",
    "is_festive_season",
    "resolve_seasonal_asset_path",
]