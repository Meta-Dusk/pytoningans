-- ==============================================================================
-- Migration 002: Mod & Modpack Required / Optional Dependencies
-- ==============================================================================
-- Run this script once in the Supabase SQL Editor. It is safe to re-run.

alter table public.mods
  add column if not exists dependencies text[] not null default '{}',
  add column if not exists optional_dependencies text[] not null default '{}';

alter table public.mod_releases
  add column if not exists dependencies text[] not null default '{}',
  add column if not exists optional_dependencies text[] not null default '{}';
