-- Pruebas de la migración de ingreso por código y roles. Se corren sobre el simulador:
--   supabase/pruebas/correr.sh
-- Cada bloque DO lanza "FALLA: ..." si algo no se cumple; con ON_ERROR_STOP el script se detiene ahí.
-- Cuentas de prueba (UUID fijos):
--   …001 usuario · …002 analista · …003 administrador · …004 basura vieja sin verificar · …005 recién creada

\set ON_ERROR_STOP 1
\set QUIET 1

insert into auth.users (id, email, email_confirmed_at, created_at) values
  ('00000000-0000-0000-0000-000000000001', 'Usuario@Empresa.com', now(), now() - interval '10 days'),
  ('00000000-0000-0000-0000-000000000002', 'analista@empresa.com', now(), now() - interval '10 days'),
  ('00000000-0000-0000-0000-000000000003', 'admin@empresa.com',    now(), now() - interval '10 days'),
  ('00000000-0000-0000-0000-000000000004', 'basura@empresa.com',   null,  now() - interval '2 days'),
  ('00000000-0000-0000-0000-000000000005', 'nueva@empresa.com',    null,  now());

do $$ begin
  if (select count(*) from public.perfiles) <> 5 then raise exception 'FALLA: el alta no creó los 5 perfiles'; end if;
  if (select count(*) from public.roles_usuario where rol = 'usuario') <> 5 then
    raise exception 'FALLA: toda cuenta nueva debe nacer con rol usuario'; end if;
  if (select count(*) from public.auditoria_cuentas where accion = 'alta') <> 5 then
    raise exception 'FALLA: falta la auditoría de las altas'; end if;
  if (select email from public.perfiles where id = '00000000-0000-0000-0000-000000000001') <> 'usuario@empresa.com' then
    raise exception 'FALLA: el email del perfil debe guardarse en minúsculas'; end if;
  raise notice 'ok 1 · alta: perfil, rol usuario y auditoría';
end $$;

-- Semilla manual (como primer_administrador.sql, corre como postgres)
update public.roles_usuario set rol = 'analista' where user_id = '00000000-0000-0000-0000-000000000002';
update public.roles_usuario set rol = 'administrador' where user_id = '00000000-0000-0000-0000-000000000003';

-- ───── Hooks (corren como supabase_auth_admin) ─────
set role supabase_auth_admin;
do $$
declare r jsonb;
begin
  r := public.hook_token_con_rol(
    '{"user_id": "00000000-0000-0000-0000-000000000003", "claims": {"sub": "x", "role": "authenticated"}}');
  if r -> 'claims' ->> 'user_role' <> 'administrador' or r -> 'claims' ->> 'estado_cuenta' <> 'activo'
     or r -> 'claims' ->> 'role' <> 'authenticated' then
    raise exception 'FALLA: el token debe llevar user_role y estado_cuenta sin perder los claims: %', r; end if;
  r := public.hook_token_con_rol('{"user_id": "00000000-0000-0000-0000-00000000ffff", "claims": {}}');
  if r -> 'claims' -> 'user_role' <> 'null'::jsonb then
    raise exception 'FALLA: una cuenta sin rol debe llevar user_role null: %', r; end if;

  if public.hook_antes_de_crear_usuario('{"user": {"email": "x@mailinator.com"}}') -> 'error' ->> 'http_code' <> '403'
     or public.hook_antes_de_crear_usuario('{"user": {"email": "x@Sub.Mailinator.COM"}}') -> 'error' is null then
    raise exception 'FALLA: debe rechazar dominios desechables y sus subdominios'; end if;
  if public.hook_antes_de_crear_usuario('{"user": {"email": "x@notmailinator.com"}}') <> '{}'::jsonb
     or public.hook_antes_de_crear_usuario('{"user": {"email": "x@empresa.com"}}') <> '{}'::jsonb
     or public.hook_antes_de_crear_usuario('{"user": {"phone": "+573000000000"}}') <> '{}'::jsonb then
    raise exception 'FALLA: no debe rechazar dominios legítimos ni cuentas sin correo'; end if;
  raise notice 'ok 2 · hooks: claims de rol y bloqueo de correos desechables';
end $$;
reset role;

-- ───── usuario ─────
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-000000000001', false) \g /dev/null
do $$
declare n int;
begin
  if (select count(*) from public.perfiles) <> 1 or (select count(*) from public.roles_usuario) <> 1 then
    raise exception 'FALLA: un usuario solo ve su perfil y su rol'; end if;
  if (select count(*) from public.auditoria_cuentas) <> 0 or (select count(*) from public.dominios_bloqueados) <> 0 then
    raise exception 'FALLA: un usuario no ve auditoría ni dominios'; end if;
  if public.mi_rol() <> 'usuario' or public.tiene_rol('analista', 'administrador') then
    raise exception 'FALLA: mi_rol/tiene_rol'; end if;

  update public.perfiles set nombre = 'Ana' where id = '00000000-0000-0000-0000-000000000001';
  update public.perfiles set nombre = 'Hackeo' where id = '00000000-0000-0000-0000-000000000002';
  get diagnostics n = row_count;
  if n <> 0 then raise exception 'FALLA: un usuario no puede editar perfiles ajenos'; end if;

  begin
    update public.perfiles set estado = 'activo' where id = '00000000-0000-0000-0000-000000000001';
    raise exception 'FALLA: un usuario no puede cambiar su estado';
  exception when insufficient_privilege then null; end;
  begin
    update public.roles_usuario set rol = 'administrador' where user_id = '00000000-0000-0000-0000-000000000001';
    raise exception 'FALLA: un usuario no puede escribir roles';
  exception when insufficient_privilege then null; end;
  begin
    insert into public.roles_usuario (user_id, rol) values ('00000000-0000-0000-0000-000000000005', 'administrador');
    raise exception 'FALLA: un usuario no puede insertar roles';
  exception when insufficient_privilege then null; end;
  begin
    perform public.asignar_rol('00000000-0000-0000-0000-000000000001', 'administrador');
    raise exception 'FALLA: un usuario no puede asignarse roles';
  exception when insufficient_privilege then null; end;
  begin
    insert into public.dominios_bloqueados (dominio) values ('competencia.com');
    raise exception 'FALLA: un usuario no puede bloquear dominios';
  exception when insufficient_privilege then null; end;
  begin
    perform public.limpiar_cuentas_sin_verificar(1);
    raise exception 'FALLA: un usuario no puede borrar cuentas';
  exception when insufficient_privilege then null; end;
  raise notice 'ok 3 · usuario: ve y edita solo lo suyo, no toca roles ni estado';
end $$;
reset role;
do $$ begin
  if (select nombre from public.perfiles where id = '00000000-0000-0000-0000-000000000001') <> 'Ana' then
    raise exception 'FALLA: el usuario debe poder cambiar su nombre'; end if;
end $$;

-- ───── analista ─────
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-000000000002', false) \g /dev/null
do $$ begin
  if (select count(*) from public.perfiles) <> 5 then raise exception 'FALLA: un analista ve todos los perfiles'; end if;
  if (select count(*) from public.roles_usuario) <> 1 or (select count(*) from public.auditoria_cuentas) <> 0 then
    raise exception 'FALLA: un analista no ve roles ajenos ni auditoría'; end if;
  begin
    perform public.asignar_rol('00000000-0000-0000-0000-000000000001', 'analista');
    raise exception 'FALLA: un analista no puede asignar roles';
  exception when insufficient_privilege then null; end;
  raise notice 'ok 4 · analista: ve perfiles, no administra';
end $$;
reset role;

-- ───── administrador ─────
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-000000000003', false) \g /dev/null
do $$ begin
  if (select count(*) from public.roles_usuario) <> 5 or (select count(*) from public.auditoria_cuentas) < 5 then
    raise exception 'FALLA: un administrador ve todos los roles y la auditoría'; end if;

  perform public.asignar_rol('00000000-0000-0000-0000-000000000001', 'analista');
  perform public.asignar_rol('00000000-0000-0000-0000-000000000001', 'analista');    -- idempotente
  if (select count(*) from public.auditoria_cuentas
      where user_id = '00000000-0000-0000-0000-000000000001' and accion = 'cambio_rol'
        and rol_anterior = 'usuario' and rol_nuevo = 'analista'
        and hecho_por = '00000000-0000-0000-0000-000000000003') <> 1 then
    raise exception 'FALLA: el cambio de rol debe auditarse una sola vez con quién lo hizo'; end if;

  begin
    perform public.asignar_rol('00000000-0000-0000-0000-000000000003', 'usuario');
    raise exception 'FALLA: no se puede quitar el rol al último administrador';
  exception when insufficient_privilege then null; end;
  begin
    perform public.asignar_rol('00000000-0000-0000-0000-00000000ffff', 'analista');
    raise exception 'FALLA: asignar rol a una cuenta inexistente debe fallar';
  exception when no_data_found then null; end;

  perform public.cambiar_estado_cuenta('00000000-0000-0000-0000-000000000002', 'suspendido', 'prueba');
  begin
    perform public.cambiar_estado_cuenta('00000000-0000-0000-0000-000000000003', 'suspendido');
    raise exception 'FALLA: un administrador no puede suspenderse a sí mismo';
  exception when insufficient_privilege then null; end;
  begin
    perform public.cambiar_estado_cuenta('00000000-0000-0000-0000-000000000001', 'borrado');
    raise exception 'FALLA: estado inválido';
  exception when invalid_parameter_value then null; end;

  insert into public.dominios_bloqueados (dominio) values ('desechable.test');
  raise notice 'ok 5 · administrador: asigna roles con auditoría, protege al último admin, suspende cuentas';
end $$;
reset role;

-- ───── cuenta suspendida (el analista …002) ─────
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-000000000002', false) \g /dev/null
do $$
declare n int;
begin
  if public.mi_rol() is not null or public.tiene_rol('analista') then
    raise exception 'FALLA: una cuenta suspendida pierde su rol de inmediato'; end if;
  if (select count(*) from public.perfiles) <> 1 then
    raise exception 'FALLA: una cuenta suspendida solo ve su propio perfil'; end if;
  update public.perfiles set nombre = 'x' where id = '00000000-0000-0000-0000-000000000002';
  get diagnostics n = row_count;
  if n <> 0 then raise exception 'FALLA: una cuenta suspendida no edita su perfil'; end if;
  raise notice 'ok 6 · suspensión: efecto inmediato, sin esperar al vencimiento del token';
end $$;
reset role;

-- ───── anónimo ─────
set role anon;
do $$ begin
  begin
    perform 1 from public.perfiles;
    raise exception 'FALLA: anon no puede leer perfiles';
  exception when insufficient_privilege then null; end;
  begin
    perform public.mi_rol();
    raise exception 'FALLA: anon no puede consultar roles';
  exception when insufficient_privilege then null; end;
  raise notice 'ok 7 · anónimo: sin acceso';
end $$;
reset role;

-- ───── ingreso y limpieza (sistema) ─────
update auth.users set last_sign_in_at = now() where id = '00000000-0000-0000-0000-000000000001';
do $$
declare n int;
begin
  if (select ultimo_ingreso from public.perfiles where id = '00000000-0000-0000-0000-000000000001') is null then
    raise exception 'FALLA: el ingreso debe registrarse en el perfil'; end if;

  n := public.limpiar_cuentas_sin_verificar(24);
  if n <> 1 then raise exception 'FALLA: debe borrar solo la cuenta vieja sin verificar (borró %)', n; end if;
  if exists (select 1 from auth.users where id = '00000000-0000-0000-0000-000000000004')
     or exists (select 1 from public.perfiles where id = '00000000-0000-0000-0000-000000000004') then
    raise exception 'FALLA: la cuenta basura y su perfil deben desaparecer'; end if;
  if not exists (select 1 from auth.users where id = '00000000-0000-0000-0000-000000000005') then
    raise exception 'FALLA: una cuenta recién creada aún puede verificar su código'; end if;
  if not exists (select 1 from public.auditoria_cuentas where user_id = '00000000-0000-0000-0000-000000000004') then
    raise exception 'FALLA: la auditoría sobrevive al borrado de la cuenta'; end if;
  begin
    perform public.limpiar_cuentas_sin_verificar(0);
    raise exception 'FALLA: un plazo de 0 horas debe rechazarse';
  exception when invalid_parameter_value then null; end;
  raise notice 'ok 8 · ingreso registrado y limpieza de cuentas basura';
end $$;

-- ───── ingreso con contraseña en vez de código (administrador …003) ─────
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-000000000003', false) \g /dev/null
select set_config('request.jwt.claims', '{"amr": [{"method": "password", "timestamp": 1}]}', false) \g /dev/null
do $$ begin
  if public.mi_rol() is not null or public.tiene_rol('administrador') then
    raise exception 'FALLA: una sesión abierta con contraseña no recibe permisos de rol'; end if;
  if (select count(*) from public.roles_usuario) <> 1 then
    raise exception 'FALLA: sin rol, el administrador solo ve su propia fila'; end if;
  begin
    perform public.asignar_rol('00000000-0000-0000-0000-000000000005', 'analista');
    raise exception 'FALLA: con contraseña no se administra';
  exception when insufficient_privilege then null; end;
end $$;
select set_config('request.jwt.claims', '{"amr": [{"method": "otp", "timestamp": 1}]}', false) \g /dev/null
do $$ begin
  if public.mi_rol() <> 'administrador' then raise exception 'FALLA: con código el administrador recupera su rol'; end if;
  raise notice 'ok 9 · el ingreso con contraseña no da permisos; el código sí';
end $$;
reset role;

\echo 'TODAS LAS PRUEBAS PASARON'
