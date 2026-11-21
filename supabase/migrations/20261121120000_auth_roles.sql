-- =====================================================================================================
-- BLINDAJE PSA · Ingreso con código de verificación y roles (Supabase)
--
-- Roles: usuario · analista · administrador. Cada uno tiene su propia interfaz.
-- Ingreso sin contraseña: en CADA ingreso Supabase envía un código de un solo uso al correo
-- (signInWithOtp + verifyOtp). Esto, más el bloqueo de correos desechables y la limpieza de cuentas que
-- nunca verificaron su código, ataca las cuentas basura.
--
-- Cómo se usa: SQL Editor de Supabase → pegar y ejecutar (o `supabase db push` con la CLI).
-- Después, en el Dashboard, activar los dos hooks (ver supabase/README.md).
--
-- Decisiones de seguridad:
--   · El rol vive en public.roles_usuario, NO en el perfil: el usuario puede editar su perfil pero no su rol.
--   · Los permisos se comprueban contra la tabla (public.tiene_rol), no contra el JWT: quitar un rol o
--     suspender una cuenta tiene efecto inmediato, sin esperar a que el token venza. El rol en el JWT
--     (claim user_role) sirve para que el frontend elija la interfaz.
--   · Solo un administrador cambia roles o suspende cuentas, siempre por funciones que dejan auditoría.
--   · Nunca puede quedar el sistema sin administradores.
--   · Supabase no permite apagar el ingreso con contraseña mientras el proveedor Email esté activo. Para que
--     el código sea obligatorio, una sesión abierta con contraseña (claim amr = password) no recibe los
--     permisos de ningún rol.
-- =====================================================================================================

begin;

-- ─────────────────────────────────────────── Tipos y tablas ───────────────────────────────────────────

create type public.app_role as enum ('usuario', 'analista', 'administrador');

create table public.perfiles (
  id             uuid primary key references auth.users (id) on delete cascade,
  email          text,
  nombre         text check (nombre is null or char_length(nombre) between 1 and 120),
  estado         text not null default 'activo' check (estado in ('activo', 'suspendido')),
  creado_en      timestamptz not null default now(),
  ultimo_ingreso timestamptz
);
comment on table public.perfiles is 'Datos de cada cuenta. El usuario solo puede cambiar su nombre.';

create table public.roles_usuario (
  user_id      uuid primary key references auth.users (id) on delete cascade,
  rol          public.app_role not null default 'usuario',
  asignado_por uuid references auth.users (id) on delete set null,
  asignado_en  timestamptz not null default now()
);
comment on table public.roles_usuario is 'Un rol por cuenta. Solo se modifica con public.asignar_rol().';
create index roles_usuario_rol_idx on public.roles_usuario (rol);

create table public.auditoria_cuentas (
  id           bigint generated always as identity primary key,
  user_id      uuid not null,               -- sin FK: el registro sobrevive al borrado de la cuenta
  accion       text not null check (accion in ('alta', 'cambio_rol', 'suspension', 'reactivacion')),
  rol_anterior public.app_role,
  rol_nuevo    public.app_role,
  hecho_por    uuid,                        -- null = el sistema
  motivo       text,
  hecho_en     timestamptz not null default now()
);
comment on table public.auditoria_cuentas is 'Quién cambió qué rol o estado, y cuándo. Solo inserta el sistema.';
create index auditoria_cuentas_user_idx on public.auditoria_cuentas (user_id, hecho_en desc);

create table public.dominios_bloqueados (
  dominio   text primary key check (dominio = lower(dominio) and dominio !~ '[@\s]'),
  motivo    text not null default 'correo desechable',
  creado_en timestamptz not null default now()
);
comment on table public.dominios_bloqueados is 'Dominios de correo que no pueden crear cuentas (incluye sus subdominios).';

insert into public.dominios_bloqueados (dominio) values
  ('mailinator.com'), ('guerrillamail.com'), ('guerrillamail.info'), ('sharklasers.com'), ('10minutemail.com'),
  ('tempmail.com'), ('temp-mail.org'), ('yopmail.com'), ('trashmail.com'), ('getnada.com'), ('dispostable.com'),
  ('maildrop.cc'), ('throwawaymail.com'), ('fakeinbox.com'), ('mintemail.com'), ('mohmal.com'), ('emailondeck.com')
on conflict do nothing;

-- ─────────────────────────────────────────── Funciones de permisos ────────────────────────────────────

-- ¿La sesión actual se abrió con contraseña? (claim amr del JWT de Supabase). El ingreso válido es por código.
create function public.ingreso_con_contrasena()
returns boolean
language sql stable set search_path = ''
as $$
  select exists (
    select 1 from jsonb_array_elements(coalesce(auth.jwt() -> 'amr', '[]'::jsonb)) as m
    where m ->> 'method' = 'password'
  );
$$;

-- Rol de la persona que consulta: null si no tiene sesión, si su cuenta está suspendida o si ingresó con
-- contraseña en vez de código. Útil para el frontend.
-- security definer: lee las tablas aunque la RLS no se lo permita al usuario.
create function public.mi_rol()
returns public.app_role
language sql stable security definer set search_path = ''
as $$
  select r.rol
  from public.roles_usuario r
  join public.perfiles p on p.id = r.user_id
  where r.user_id = (select auth.uid())
    and p.estado = 'activo'
    and not public.ingreso_con_contrasena();
$$;

-- ¿La persona que consulta tiene alguno de estos roles? Se usa en las políticas RLS y en las funciones.
create function public.tiene_rol(variadic roles public.app_role[])
returns boolean
language sql stable security definer set search_path = ''
as $$
  select coalesce(public.mi_rol() = any (roles), false);
$$;

-- ─────────────────────────────────────────── Altas e ingresos ─────────────────────────────────────────

-- Toda cuenta nueva nace con perfil y rol "usuario". Los roles superiores solo los da un administrador.
create function public.crear_perfil_y_rol()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  insert into public.perfiles (id, email) values (new.id, lower(new.email));
  insert into public.roles_usuario (user_id, rol) values (new.id, 'usuario');
  insert into public.auditoria_cuentas (user_id, accion, rol_nuevo) values (new.id, 'alta', 'usuario');
  return new;
end;
$$;

create trigger al_crear_usuario
  after insert on auth.users
  for each row execute function public.crear_perfil_y_rol();

-- Cada ingreso exitoso (código verificado) actualiza last_sign_in_at en auth.users.
create function public.registrar_ingreso()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  update public.perfiles set ultimo_ingreso = new.last_sign_in_at where id = new.id;
  return new;
end;
$$;

create trigger al_ingresar
  after update of last_sign_in_at on auth.users
  for each row
  when (new.last_sign_in_at is distinct from old.last_sign_in_at)
  execute function public.registrar_ingreso();

-- ─────────────────────────────────────────── Administración (solo administradores) ────────────────────

create function public.asignar_rol(p_user_id uuid, p_rol public.app_role)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_anterior public.app_role;
begin
  if not public.tiene_rol('administrador') then
    raise exception 'Solo un administrador puede asignar roles' using errcode = '42501';
  end if;

  -- Bloquea las filas de administradores: dos administradores que se quitan el rol a la vez no pueden
  -- dejar el sistema sin ninguno.
  perform 1 from public.roles_usuario where rol = 'administrador' for update;

  select rol into v_anterior from public.roles_usuario where user_id = p_user_id for update;
  if not found then
    raise exception 'La cuenta % no existe', p_user_id using errcode = 'P0002';
  end if;
  if v_anterior = p_rol then
    return;
  end if;
  if v_anterior = 'administrador'
     and (select count(*) from public.roles_usuario where rol = 'administrador') = 1 then
    raise exception 'No se puede quitar el rol al último administrador' using errcode = '42501';
  end if;

  update public.roles_usuario
     set rol = p_rol, asignado_por = auth.uid(), asignado_en = now()
   where user_id = p_user_id;
  insert into public.auditoria_cuentas (user_id, accion, rol_anterior, rol_nuevo, hecho_por)
  values (p_user_id, 'cambio_rol', v_anterior, p_rol, auth.uid());
end;
$$;

create function public.cambiar_estado_cuenta(p_user_id uuid, p_estado text, p_motivo text default null)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_anterior text;
begin
  if not public.tiene_rol('administrador') then
    raise exception 'Solo un administrador puede suspender o reactivar cuentas' using errcode = '42501';
  end if;
  if p_estado not in ('activo', 'suspendido') then
    raise exception 'Estado inválido: %', p_estado using errcode = '22023';
  end if;
  if p_user_id = auth.uid() then
    raise exception 'Un administrador no puede cambiar el estado de su propia cuenta' using errcode = '42501';
  end if;

  select estado into v_anterior from public.perfiles where id = p_user_id for update;
  if not found then
    raise exception 'La cuenta % no existe', p_user_id using errcode = 'P0002';
  end if;
  if v_anterior = p_estado then
    return;
  end if;

  update public.perfiles set estado = p_estado where id = p_user_id;
  insert into public.auditoria_cuentas (user_id, accion, hecho_por, motivo)
  values (p_user_id, case p_estado when 'suspendido' then 'suspension' else 'reactivacion' end, auth.uid(), p_motivo);
end;
$$;

-- ─────────────────────────────────────────── Hooks de Supabase Auth ───────────────────────────────────

-- Custom Access Token Hook: agrega al JWT el rol y el estado para que el frontend elija la interfaz.
-- (Los permisos reales se comprueban contra la tabla; ver public.tiene_rol.)
create function public.hook_token_con_rol(event jsonb)
returns jsonb
language plpgsql stable
as $$
declare
  v_claims jsonb := coalesce(event -> 'claims', '{}'::jsonb);
  v_rol    public.app_role;
  v_estado text;
begin
  select r.rol, p.estado into v_rol, v_estado
  from public.roles_usuario r
  join public.perfiles p on p.id = r.user_id
  where r.user_id = (event ->> 'user_id')::uuid;

  v_claims := jsonb_set(v_claims, '{user_role}', coalesce(to_jsonb(v_rol::text), 'null'::jsonb));
  v_claims := jsonb_set(v_claims, '{estado_cuenta}', coalesce(to_jsonb(v_estado), 'null'::jsonb));
  return jsonb_set(event, '{claims}', v_claims);
end;
$$;

-- Before User Created Hook: rechaza correos de dominios desechables (y sus subdominios) antes de crear
-- la cuenta. Devuelve {} para permitir o {"error": {...}} para rechazar.
create function public.hook_antes_de_crear_usuario(event jsonb)
returns jsonb
language plpgsql stable
as $$
declare
  v_email   text := lower(coalesce(event -> 'user' ->> 'email', ''));
  v_dominio text := split_part(v_email, '@', 2);
begin
  if v_dominio = '' then
    return '{}'::jsonb;
  end if;
  if exists (
    select 1 from public.dominios_bloqueados d
    where v_dominio = d.dominio or v_dominio like '%.' || d.dominio
  ) then
    return jsonb_build_object('error', jsonb_build_object(
      'http_code', 403,
      'message', 'No se permiten correos temporales o desechables. Usa un correo personal o de trabajo.'));
  end if;
  return '{}'::jsonb;
end;
$$;

-- Los hooks los ejecuta el rol supabase_auth_admin y nadie más.
grant usage on schema public to supabase_auth_admin;
grant execute on function public.hook_token_con_rol(jsonb) to supabase_auth_admin;
grant execute on function public.hook_antes_de_crear_usuario(jsonb) to supabase_auth_admin;
revoke execute on function public.hook_token_con_rol(jsonb) from authenticated, anon, public;
revoke execute on function public.hook_antes_de_crear_usuario(jsonb) from authenticated, anon, public;
grant select on public.roles_usuario, public.perfiles, public.dominios_bloqueados to supabase_auth_admin;

-- ─────────────────────────────────────────── Limpieza de cuentas basura ───────────────────────────────

-- Con el ingreso por código, la cuenta se crea al pedir el código. Si nunca se verifica, queda basura:
-- esta función la borra pasado un plazo. Se programa con pg_cron (ver al final).
create function public.limpiar_cuentas_sin_verificar(p_horas integer default 24)
returns integer
language plpgsql security definer set search_path = ''
as $$
declare
  v_borradas integer;
begin
  if p_horas < 1 then
    raise exception 'El plazo debe ser de al menos 1 hora' using errcode = '22023';
  end if;
  delete from auth.users
  where email_confirmed_at is null
    and last_sign_in_at is null
    and created_at < now() - make_interval(hours => p_horas);
  get diagnostics v_borradas = row_count;
  return v_borradas;
end;
$$;

-- ─────────────────────────────────────────── Privilegios ──────────────────────────────────────────────

-- Funciones administrativas: nadie sin sesión; las de administración validan el rol por dentro.
revoke execute on function public.tiene_rol(public.app_role[]) from public, anon;
revoke execute on function public.ingreso_con_contrasena() from public, anon;
grant execute on function public.ingreso_con_contrasena() to authenticated;
revoke execute on function public.mi_rol() from public, anon;
revoke execute on function public.asignar_rol(uuid, public.app_role) from public, anon;
revoke execute on function public.cambiar_estado_cuenta(uuid, text, text) from public, anon;
revoke execute on function public.limpiar_cuentas_sin_verificar(integer) from public, anon, authenticated;
revoke execute on function public.crear_perfil_y_rol() from public, anon, authenticated;
revoke execute on function public.registrar_ingreso() from public, anon, authenticated;
grant execute on function public.tiene_rol(public.app_role[]) to authenticated;
grant execute on function public.mi_rol() to authenticated;
grant execute on function public.asignar_rol(uuid, public.app_role) to authenticated;
grant execute on function public.cambiar_estado_cuenta(uuid, text, text) to authenticated;

-- Tablas: anon no ve nada; authenticated solo lo que permiten las políticas de abajo.
revoke all on public.perfiles, public.roles_usuario, public.auditoria_cuentas, public.dominios_bloqueados
  from anon, authenticated;
grant select on public.perfiles, public.roles_usuario, public.auditoria_cuentas, public.dominios_bloqueados
  to authenticated;
grant update (nombre) on public.perfiles to authenticated;        -- solo el nombre, nunca estado ni email
grant insert, delete on public.dominios_bloqueados to authenticated;  -- las políticas lo limitan a admins

-- ─────────────────────────────────────────── Row Level Security ───────────────────────────────────────

alter table public.perfiles            enable row level security;
alter table public.roles_usuario       enable row level security;
alter table public.auditoria_cuentas   enable row level security;
alter table public.dominios_bloqueados enable row level security;

-- perfiles
create policy "cada cuenta ve su perfil" on public.perfiles
  for select to authenticated using (id = (select auth.uid()));
create policy "analistas y administradores ven todos los perfiles" on public.perfiles
  for select to authenticated using ((select public.tiene_rol('analista', 'administrador')));
create policy "cada cuenta activa edita su nombre" on public.perfiles
  for update to authenticated
  using (id = (select auth.uid()) and estado = 'activo')
  with check (id = (select auth.uid()));

-- roles_usuario (escritura solo por public.asignar_rol)
create policy "cada cuenta ve su rol" on public.roles_usuario
  for select to authenticated using (user_id = (select auth.uid()));
create policy "administradores ven todos los roles" on public.roles_usuario
  for select to authenticated using ((select public.tiene_rol('administrador')));

-- auditoria_cuentas (escritura solo por funciones del sistema)
create policy "administradores ven la auditoría" on public.auditoria_cuentas
  for select to authenticated using ((select public.tiene_rol('administrador')));

-- dominios_bloqueados
create policy "administradores ven los dominios bloqueados" on public.dominios_bloqueados
  for select to authenticated using ((select public.tiene_rol('administrador')));
create policy "administradores agregan dominios" on public.dominios_bloqueados
  for insert to authenticated with check ((select public.tiene_rol('administrador')));
create policy "administradores quitan dominios" on public.dominios_bloqueados
  for delete to authenticated using ((select public.tiene_rol('administrador')));

-- Lectura para los hooks de Auth (corren como supabase_auth_admin)
create policy "hooks de auth leen roles" on public.roles_usuario
  for select to supabase_auth_admin using (true);
create policy "hooks de auth leen perfiles" on public.perfiles
  for select to supabase_auth_admin using (true);
create policy "hooks de auth leen dominios" on public.dominios_bloqueados
  for select to supabase_auth_admin using (true);

commit;

-- ─────────────────────────────────────────── Programar la limpieza (opcional) ─────────────────────────
-- Requiere la extensión pg_cron (Dashboard → Database → Extensions → pg_cron). Ejecutar aparte:
--
--   select cron.schedule('limpiar-cuentas-sin-verificar', '17 * * * *',
--                        $$select public.limpiar_cuentas_sin_verificar(24)$$);
