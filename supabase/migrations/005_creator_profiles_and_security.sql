-- ==============================================================================
-- Migration 005: Public Creator Profiles & RLS Security Hardening
-- ==============================================================================
-- Safe, idempotent migration for existing Supabase deployments.
-- Run in the Supabase SQL Editor after 004_author_avatars.sql.
-- 1. Public creator profiles table (allows anyone to view creator bios/handles)
create table if not exists public.profiles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  username text not null check (char_length(username) between 1 and 32),
  bio text not null default '' check (char_length(bio) <= 240),
  avatar_url text check (
    avatar_url is null
    or char_length(avatar_url) <= 500
  ),
  github_username text check (
    github_username is null
    or char_length(github_username) <= 39
  ),
  created_at timestamp with time zone not null default now(),
  updated_at timestamp with time zone not null default now()
);

drop trigger if exists set_profiles_updated_at on public.profiles;

create trigger set_profiles_updated_at
before update on public.profiles for each row
execute function public.handle_updated_at ();

-- Seed existing creator_roles entries into public.profiles
insert into
  public.profiles (user_id, username, github_username)
select
  user_id,
  coalesce(
    nullif(left(handle, 32), ''),
    nullif(left(github_username, 32), ''),
    'Creator'
  ),
  left(github_username, 39)
from
  public.creator_roles
on conflict (user_id) do nothing;

-- 2. Admin helper function (avoids recursive policy checks on public.admins)
create or replace function public.is_admin_user () returns boolean language sql stable security definer
set
  search_path = '' as $$
  select exists (
    select 1
    from public.admins
    where user_id = auth.uid ()
  );
$$;

grant
execute on function public.is_admin_user () to anon,
authenticated;

-- 3. Public download counter RPCs (replaces anonymous table UPDATEs)
create or replace function public.increment_mod_downloads (target_mod_id text) returns void language plpgsql security definer
set
  search_path = '' as $$
begin
  update public.mods
  set downloads = downloads + 1
  where id = target_mod_id;
end;
$$;

create or replace function public.increment_collection_downloads (target_collection_id text) returns void language plpgsql security definer
set
  search_path = '' as $$
begin
  update public.mod_collections
  set downloads = downloads + 1
  where id = target_collection_id;
end;
$$;

grant
execute on function public.increment_mod_downloads (text) to anon,
authenticated;

grant
execute on function public.increment_collection_downloads (text) to anon,
authenticated;

-- 4. Enable RLS on public.profiles
alter table public.profiles enable row level security;

drop policy if exists "Profiles are viewable by everyone" on public.profiles;

create policy "Profiles are viewable by everyone" on public.profiles for
select
  using (true);

drop policy if exists "Users can insert their own profile" on public.profiles;

create policy "Users can insert their own profile" on public.profiles for insert
with
  check (
    (
      select
        auth.role ()
    ) = 'authenticated'
    and (
      select
        auth.uid ()
    ) = user_id
  );

drop policy if exists "Users can update their own profile" on public.profiles;

create policy "Users can update their own profile" on public.profiles
for update
  using (
    (
      select
        auth.uid ()
    ) = user_id
  )
with
  check (
    (
      select
        auth.uid ()
    ) = user_id
  );

drop policy if exists "Users can delete their own profile" on public.profiles;

create policy "Users can delete their own profile" on public.profiles for delete using (
  (
    select
      auth.uid ()
  ) = user_id
);

-- 5. Remove anon write/delete bypasses across all tables
-- --- public.admins ---
drop policy if exists "Admins are viewable by authenticated users" on public.admins;

create policy "Admins are viewable by authenticated users" on public.admins for
select
  using (
    (
      select
        auth.role ()
    ) = 'authenticated'
  );

-- --- public.mods ---
drop policy if exists "Authenticated creators can publish mods" on public.mods;

create policy "Authenticated creators can publish mods" on public.mods for insert
with
  check (
    (
      select
        auth.role ()
    ) = 'authenticated'
    and (
      select
        auth.uid ()
    ) = author_id
    and (
      verification_status = 'pending'
      or public.is_admin_user ()
    )
  );

drop policy if exists "Creators and admins can update mods" on public.mods;

create policy "Creators and admins can update mods" on public.mods
for update
  using (
    (
      select
        auth.uid ()
    ) = author_id
    or public.is_admin_user ()
  )
with
  check (
    public.is_admin_user ()
    or (
      (
        select
          auth.uid ()
      ) = author_id
      and verification_status = 'pending'
      and verified_by is null
      and verified_at is null
    )
  );

drop policy if exists "Creators can delete their own mods" on public.mods;

create policy "Creators can delete their own mods" on public.mods for delete using (
  (
    select
      auth.uid ()
  ) = author_id
  or public.is_admin_user ()
);

-- --- public.mod_releases ---
drop policy if exists "Creators can add releases for their mods" on public.mod_releases;

create policy "Creators can add releases for their mods" on public.mod_releases for insert
with
  check (
    (
      select
        auth.role ()
    ) = 'authenticated'
    and exists (
      select
        1
      from
        public.mods
      where
        id = mod_releases.mod_id
        and author_id = (
          select
            auth.uid ()
        )
    )
  );

drop policy if exists "Creators and admins can update releases" on public.mod_releases;

create policy "Creators and admins can update releases" on public.mod_releases
for update
  using (
    exists (
      select
        1
      from
        public.mods
      where
        id = mod_releases.mod_id
        and author_id = (
          select
            auth.uid ()
        )
    )
    or public.is_admin_user ()
  )
with
  check (
    exists (
      select
        1
      from
        public.mods
      where
        id = mod_releases.mod_id
        and author_id = (
          select
            auth.uid ()
        )
    )
    or public.is_admin_user ()
  );

drop policy if exists "Creators can delete releases of their own mods" on public.mod_releases;

create policy "Creators can delete releases of their own mods" on public.mod_releases for delete using (
  exists (
    select
      1
    from
      public.mods
    where
      id = mod_releases.mod_id
      and author_id = (
        select
          auth.uid ()
      )
  )
  or public.is_admin_user ()
);

-- --- public.mod_ratings ---
drop policy if exists "Authenticated users can submit ratings" on public.mod_ratings;

create policy "Authenticated users can submit ratings" on public.mod_ratings for insert
with
  check (
    (
      select
        auth.role ()
    ) = 'authenticated'
    and (
      select
        auth.uid ()
    ) = user_id
  );

drop policy if exists "Authenticated users can update their ratings" on public.mod_ratings;

create policy "Authenticated users can update their ratings" on public.mod_ratings
for update
  using (
    (
      select
        auth.uid ()
    ) = user_id
  )
with
  check (
    (
      select
        auth.uid ()
    ) = user_id
  );

drop policy if exists "Authenticated users can delete their ratings" on public.mod_ratings;

create policy "Authenticated users can delete their ratings" on public.mod_ratings for delete using (
  (
    select
      auth.uid ()
  ) = user_id
);

-- --- public.mod_collections ---
drop policy if exists "Authenticated users can publish collections" on public.mod_collections;

create policy "Authenticated users can publish collections" on public.mod_collections for insert
with
  check (
    (
      select
        auth.role ()
    ) = 'authenticated'
    and (
      select
        auth.uid ()
    ) = author_id
  );

drop policy if exists "Creators and admins can update collections" on public.mod_collections;

create policy "Creators and admins can update collections" on public.mod_collections
for update
  using (
    (
      select
        auth.uid ()
    ) = author_id
    or public.is_admin_user ()
  )
with
  check (
    (
      select
        auth.uid ()
    ) = author_id
    or public.is_admin_user ()
  );

drop policy if exists "Creators and admins can delete collections" on public.mod_collections;

create policy "Creators and admins can delete collections" on public.mod_collections for delete using (
  (
    select
      auth.uid ()
  ) = author_id
  or public.is_admin_user ()
);

-- 6. Tighten table grants (anon is read-only; authenticated can write subject to RLS)
revoke all on table public.admins
from
  anon;

grant
select
  on table public.admins to authenticated;

revoke insert,
update,
delete on table public.mods
from
  anon;

grant
select
  on table public.mods to anon;

grant
select
,
  insert,
update,
delete on table public.mods to authenticated;

revoke insert,
update,
delete on table public.mod_releases
from
  anon;

grant
select
  on table public.mod_releases to anon;

grant
select
,
  insert,
update,
delete on table public.mod_releases to authenticated;

revoke insert,
update,
delete on table public.mod_ratings
from
  anon;

grant
select
  on table public.mod_ratings to anon;

grant
select
,
  insert,
update,
delete on table public.mod_ratings to authenticated;

revoke insert,
update,
delete on table public.mod_collections
from
  anon;

grant
select
  on table public.mod_collections to anon;

grant
select
,
  insert,
update,
delete on table public.mod_collections to authenticated;

grant
select
  on table public.profiles to anon;

grant
select
,
  insert,
update,
delete on table public.profiles to authenticated;

-- 7. CHECK length and size constraints (NOT VALID so legacy rows never block migration)
do $$
begin
  -- public.mods
  if not exists (select 1 from pg_constraint where conname = 'mods_id_len_check') then
    alter table public.mods add constraint mods_id_len_check check (char_length(id) between 1 and 64) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mods_name_len_check') then
    alter table public.mods add constraint mods_name_len_check check (char_length(name) between 1 and 80) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mods_author_len_check') then
    alter table public.mods add constraint mods_author_len_check check (char_length(author) between 1 and 32) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mods_desc_len_check') then
    alter table public.mods add constraint mods_desc_len_check check (char_length(description) <= 1000) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mods_size_bytes_check') then
    alter table public.mods add constraint mods_size_bytes_check check (size_bytes >= 0 and size_bytes <= 262144000) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mods_tags_count_check') then
    alter table public.mods add constraint mods_tags_count_check check (cardinality(tags) <= 10) not valid;
  end if;

  -- public.mod_releases
  if not exists (select 1 from pg_constraint where conname = 'mod_releases_version_len_check') then
    alter table public.mod_releases add constraint mod_releases_version_len_check check (char_length(version) between 1 and 32) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mod_releases_changelog_len_check') then
    alter table public.mod_releases add constraint mod_releases_changelog_len_check check (char_length(changelog) <= 4000) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mod_releases_size_bytes_check') then
    alter table public.mod_releases add constraint mod_releases_size_bytes_check check (size_bytes >= 0 and size_bytes <= 262144000) not valid;
  end if;

  -- public.mod_collections
  if not exists (select 1 from pg_constraint where conname = 'mod_collections_id_len_check') then
    alter table public.mod_collections add constraint mod_collections_id_len_check check (char_length(id) between 1 and 64) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mod_collections_name_len_check') then
    alter table public.mod_collections add constraint mod_collections_name_len_check check (char_length(name) between 1 and 80) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mod_collections_author_len_check') then
    alter table public.mod_collections add constraint mod_collections_author_len_check check (char_length(author) between 1 and 32) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mod_collections_desc_len_check') then
    alter table public.mod_collections add constraint mod_collections_desc_len_check check (char_length(description) <= 1000) not valid;
  end if;
  if not exists (select 1 from pg_constraint where conname = 'mod_collections_tags_count_check') then
    alter table public.mod_collections add constraint mod_collections_tags_count_check check (cardinality(tags) <= 10) not valid;
  end if;
end $$;
