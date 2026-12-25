-- Migration 001: GitHub-hosted mod storage metadata
alter table public.mods
add column if not exists repo_url text;

alter table public.mod_releases
add column if not exists package_hash text;

-- Optional cleanup if you previously created the legacy 'mods' storage bucket:
-- drop policy if exists "Allow owners and admins to select mod packages" on storage.objects;
-- drop policy if exists "Allow uploading mod packages" on storage.objects;
-- drop policy if exists "Allow updating mod packages" on storage.objects;
-- drop policy if exists "Allow deleting mod packages" on storage.objects;
--
-- Note: Supabase blocks direct SQL DELETE statements on storage.objects and
-- storage.buckets via the storage.protect_delete() trigger. To remove the
-- legacy 'mods' bucket itself, empty and delete it in the Supabase Dashboard
-- under Storage (or via the Storage API).
