-- Simulador mínimo de Supabase para probar la migración en un Postgres local (NO se ejecuta en Supabase).
-- Reproduce lo que la migración usa: roles anon/authenticated/supabase_auth_admin, la tabla auth.users y
-- las funciones auth.uid() / auth.jwt(), que en Supabase leen el JWT de la petición.

create role anon nologin;
create role authenticated nologin;
create role supabase_auth_admin nologin;

create schema auth;
create table auth.users (
  id                 uuid primary key default gen_random_uuid(),
  email              text,
  email_confirmed_at timestamptz,
  last_sign_in_at    timestamptz,
  created_at         timestamptz not null default now()
);

create function auth.uid() returns uuid language sql stable as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
$$;
create function auth.jwt() returns jsonb language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb
$$;

grant usage on schema auth to anon, authenticated, supabase_auth_admin;
grant execute on all functions in schema auth to anon, authenticated, supabase_auth_admin;
grant usage on schema public to anon, authenticated;
