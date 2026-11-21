-- Primer administrador de BLINDAJE PSA.
--
-- public.asignar_rol() exige que quien la llama ya sea administrador, así que el primero se crea a mano:
--   1. La persona ingresa una vez en la aplicación con su correo y el código (así se crea su cuenta).
--   2. Reemplazar el correo de abajo y ejecutar en el SQL Editor de Supabase (corre como postgres).
-- Los siguientes administradores y analistas se asignan desde la aplicación con public.asignar_rol().

begin;

with cuenta as (
  select id from auth.users where email = lower('REEMPLAZAR@correo.com')
), anterior as (
  select r.user_id, r.rol from public.roles_usuario r join cuenta c on c.id = r.user_id
), actualizado as (
  update public.roles_usuario r
     set rol = 'administrador', asignado_por = null, asignado_en = now()
    from cuenta c
   where r.user_id = c.id and r.rol <> 'administrador'
  returning r.user_id
)
insert into public.auditoria_cuentas (user_id, accion, rol_anterior, rol_nuevo, motivo)
select a.user_id, 'cambio_rol', a.rol, 'administrador', 'primer administrador (semilla manual)'
from anterior a join actualizado u on u.user_id = a.user_id;

-- Debe devolver una fila con rol = administrador. Si no devuelve nada, la cuenta aún no existe (paso 1).
select u.email, r.rol
from auth.users u join public.roles_usuario r on r.user_id = u.id
where u.email = lower('REEMPLAZAR@correo.com');

commit;
