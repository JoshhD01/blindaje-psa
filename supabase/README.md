# Supabase · ingreso con código y roles

Tres roles, cada uno con su propia interfaz: **usuario**, **analista** y **administrador**. No hay contraseñas:
en **cada ingreso** Supabase envía un código de 6 dígitos al correo y la sesión solo se abre al verificarlo.

| Archivo | Para qué |
|---|---|
| `migrations/20261121120000_auth_roles.sql` | Todo lo de la base de datos (tablas, funciones, hooks, RLS) |
| `semillas/primer_administrador.sql` | Convierte en administrador a la primera cuenta (se corre una vez, a mano) |
| `pruebas/` | Simulador mínimo de Supabase y 9 pruebas de permisos: `sh supabase/pruebas/correr.sh` |

## Qué crea la migración

| Objeto | Qué es |
|---|---|
| `app_role` | enum `usuario` · `analista` · `administrador` |
| `perfiles` | una fila por cuenta: email, nombre, estado (`activo`/`suspendido`), último ingreso |
| `roles_usuario` | el rol de cada cuenta (separado del perfil para que nadie se lo cambie solo) |
| `auditoria_cuentas` | altas, cambios de rol, suspensiones y reactivaciones: quién, cuándo y por qué |
| `dominios_bloqueados` | correos desechables que no pueden crear cuentas (mailinator, yopmail, …) |
| `mi_rol()`, `tiene_rol(...)` | rol vigente de quien consulta; base de todas las políticas |
| `asignar_rol(user_id, rol)` | solo administradores; nunca deja el sistema sin administradores |
| `cambiar_estado_cuenta(user_id, estado, motivo)` | suspender o reactivar (solo administradores, no a sí mismos) |
| `hook_token_con_rol` | hook de Auth: pone `user_role` y `estado_cuenta` en el JWT para elegir la interfaz |
| `hook_antes_de_crear_usuario` | hook de Auth: rechaza correos desechables antes de crear la cuenta |
| `limpiar_cuentas_sin_verificar(horas)` | borra cuentas que pidieron código y nunca lo verificaron |
| Triggers en `auth.users` | toda cuenta nueva nace con perfil y rol `usuario`; cada ingreso actualiza `ultimo_ingreso` |

**Permisos (RLS):**

| | Su perfil | Todos los perfiles | Roles | Auditoría | Dominios bloqueados | Asignar rol / suspender |
|---|---|---|---|---|---|---|
| usuario | ver y cambiar su nombre | — | el suyo | — | — | — |
| analista | ver y cambiar su nombre | ver | el suyo | — | — | — |
| administrador | ver y cambiar su nombre | ver | ver todos | ver | ver, agregar, quitar | sí |
| cuenta suspendida | ver | — | el suyo | — | — | — |
| sin sesión | — | — | — | — | — | — |

Los permisos se comprueban **contra la tabla**, no contra el JWT: quitar un rol o suspender una cuenta tiene efecto
inmediato. El rol del JWT es solo para que el frontend elija qué interfaz mostrar.

## Cómo ataca las cuentas basura

1. **Código en cada ingreso**: sin acceso real al correo no hay sesión.
2. **Correos desechables bloqueados** antes de crear la cuenta (`dominios_bloqueados`, editable por administradores).
3. **Limpieza automática**: la cuenta se crea al pedir el código; si nunca se verifica, se borra a las 24 h.
4. **Sin contraseñas**: si alguien abre sesión con contraseña llamando directo a la API, esa sesión no recibe
   permisos de ningún rol (Supabase no deja apagar ese método mientras el proveedor Email esté activo).
5. **CAPTCHA y límites de envío** en el Dashboard (pasos 5 y 6) contra bots que piden códigos en masa.

## Pasos en Supabase (una sola vez)

1. **Ejecutar la migración**: SQL Editor → pegar `migrations/20261121120000_auth_roles.sql` → Run.
   (Con la CLI: `supabase link` y `supabase db push`.)
2. **Correo con código, no con enlace**: Authentication → Emails → Templates. En **Magic Link** y en
   **Confirm signup**, reemplazar `{{ .ConfirmationURL }}` por el código:
   ```html
   <h2>Tu código de BLINDAJE PSA</h2>
   <p>Ingresa este código para continuar: <strong>{{ .Token }}</strong></p>
   <p>Vence en 10 minutos. Si no lo pediste, ignora este correo.</p>
   ```
3. **Proveedor Email**: Authentication → Sign In / Providers → Email: activo, *Confirm email* activo,
   vencimiento del código (*Email OTP Expiration*) 600 s, largo 6.
4. **Hooks**: Authentication → Hooks:
   - *Customize Access Token (JWT) Claims* → Postgres → `public.hook_token_con_rol`
   - *Before User Created* → Postgres → `public.hook_antes_de_crear_usuario`
5. **CAPTCHA**: Authentication → Attack Protection → activar Cloudflare Turnstile o hCaptcha (el frontend envía
   `captchaToken` al pedir el código).
6. **Límites**: Authentication → Rate Limits → limitar correos por hora y verificaciones de código.
7. **SMTP propio** (Authentication → Emails → SMTP Settings): el correo incluido en Supabase tiene un límite muy
   bajo de envíos por hora y no sirve para usuarios reales.
8. **Limpieza programada**: Database → Extensions → `pg_cron`, y en el SQL Editor:
   ```sql
   select cron.schedule('limpiar-cuentas-sin-verificar', '17 * * * *',
                        $$select public.limpiar_cuentas_sin_verificar(24)$$);
   ```
9. **Primer administrador**: ingresar una vez en la app con ese correo y luego correr
   `semillas/primer_administrador.sql` con el correo reemplazado.

## Flujo de ingreso en el frontend

```js
// 1. Pedir el código (crea la cuenta la primera vez)
await supabase.auth.signInWithOtp({ email, options: { shouldCreateUser: true, captchaToken } })

// 2. Verificar el código que llegó al correo → abre la sesión
const { data, error } = await supabase.auth.verifyOtp({ email, token: codigo, type: 'email' })

// 3. Elegir la interfaz según el rol vigente (consulta la tabla, no el token)
const { data: rol } = await supabase.rpc('mi_rol')   // 'usuario' | 'analista' | 'administrador' | null
```

En Python (`supabase-py`): `sign_in_with_otp({"email": ..., "options": {"should_create_user": True}})`,
`verify_otp({"email": ..., "token": codigo, "type": "email"})` y `rpc("mi_rol")`.

Administración desde la interfaz de administrador:

```js
await supabase.rpc('asignar_rol', { p_user_id, p_rol: 'analista' })
await supabase.rpc('cambiar_estado_cuenta', { p_user_id, p_estado: 'suspendido', p_motivo: 'cuenta falsa' })
```

## Pruebas

`sh supabase/pruebas/correr.sh` levanta un Postgres desechable en Docker, carga un simulador mínimo de Supabase
(`auth.users`, `auth.uid()`, `auth.jwt()`, roles `anon`/`authenticated`/`supabase_auth_admin`), aplica la
migración y corre 9 pruebas: alta, hooks, permisos de cada rol, suspensión, anónimo, limpieza e ingreso con
contraseña. El simulador no reemplaza una prueba en un proyecto real de Supabase: los hooks (payload exacto) y el
envío del correo se verifican allí.
