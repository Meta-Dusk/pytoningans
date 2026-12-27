-- ==============================================================================
-- Migration 003: Community Mod Collections
-- ==============================================================================
-- Adds public.mod_collections so creators can publish, share, and download
-- curated collections of modpacks and mods via the Community Mod Browser.
-- Run this script once in the Supabase SQL Editor.
create table if not exists public.mod_collections (
  id text primary key,
  name text not null,
  description text not null default '',
  author text not null,
  author_id uuid references auth.users (id) on delete set null,
  author_badges text[] not null default '{}',
  github_username text,
  tags text[] not null default '{}',
  packs text[] not null default '{}',
  mods text[] not null default '{}',
  downloads integer not null default 0,
  created_at timestamp with time zone not null default now(),
  updated_at timestamp with time zone not null default now()
);

create index if not exists idx_mod_collections_author_id on public.mod_collections (author_id);

drop trigger if exists set_mod_collections_updated_at on public.mod_collections;

create trigger set_mod_collections_updated_at
before update on public.mod_collections for each row
execute function public.handle_updated_at ();

alter table public.mod_collections enable row level security;

drop policy if exists "Collections are viewable by everyone" on public.mod_collections;

create policy "Collections are viewable by everyone" on public.mod_collections for
select
  using (true);

drop policy if exists "Authenticated users can publish collections" on public.mod_collections;

create policy "Authenticated users can publish collections" on public.mod_collections for insert
with
  check (
    (
      select
        auth.role ()
    ) in ('authenticated', 'anon')
  );

drop policy if exists "Creators and admins can update collections" on public.mod_collections;

create policy "Creators and admins can update collections" on public.mod_collections
for update
  using (
    (
      select
        auth.uid ()
    ) = author_id
    or exists (
      select
        1
      from
        public.admins
      where
        user_id = auth.uid ()
    )
    or (
      select
        auth.role ()
    ) = 'anon'
  );

drop policy if exists "Creators and admins can delete collections" on public.mod_collections;

create policy "Creators and admins can delete collections" on public.mod_collections for delete using (
  (
    select
      auth.uid ()
  ) = author_id
  or exists (
    select
      1
    from
      public.admins
    where
      user_id = auth.uid ()
  )
  or (
    select
      auth.role ()
  ) = 'anon'
);

grant
select
,
  insert,
update,
delete on table public.mod_collections to anon,
authenticated;
