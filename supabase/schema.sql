-- Tornado Stream: each user can see, add and delete only their own history.
create table if not exists public.tornado_downloads (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  url text not null check (char_length(url) <= 2000),
  title text not null check (char_length(title) <= 500),
  quality text not null,
  created_at timestamptz not null default now()
);
create index if not exists tornado_downloads_user_idx
  on public.tornado_downloads (user_id, created_at desc);
alter table public.tornado_downloads enable row level security;
revoke all on public.tornado_downloads from anon, authenticated;
grant select, insert, delete on public.tornado_downloads to authenticated;
create policy "own rows: read" on public.tornado_downloads
  for select to authenticated using ((select auth.uid()) = user_id);
create policy "own rows: add" on public.tornado_downloads
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "own rows: delete" on public.tornado_downloads
  for delete to authenticated using ((select auth.uid()) = user_id);
