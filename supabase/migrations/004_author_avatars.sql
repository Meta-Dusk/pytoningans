-- ==============================================================================
-- PyToNingans Migration 004: Author Avatars
-- ==============================================================================
-- Adds optional `author_avatar_url` columns to `public.mods` and
-- `public.mod_collections` so creator profile pictures display in both the
-- Community Mod Browser and Community Mod Collections.
--
-- Note: `public.mods.preview_image_path` is retained and now stores the
-- optional banner preview image URL shown inside the expandable contents drawer.
-- ==============================================================================
alter table public.mods
add column if not exists author_avatar_url text;

alter table public.mod_collections
add column if not exists author_avatar_url text;
