# Punto 3: login y cierre de brechas

Plan corto del ítem 3 de [`COMERCIOS_ADMIN.md`](COMERCIOS_ADMIN.md).

## Parte de la historia que cubre

El responsable entra con usuario y contraseña, recibe una clave Bearer de alcance limitado y esa cuenta no entra a `/web`, `/json/2` ni XML-RPC.

## Alcance

- `POST /api/merchant_store/admin/login` con cuerpo `{login, password}`. Autentica con `res.users.authenticate` / `_check_credentials`, sin crear sesión web.
- Solo cuentas `merchant_store_is_api_user` activas. Personal interno, portal o credenciales inválidas: 401 con el mismo cuerpo.
- Si Comercios está apagado en la compañía del usuario: 404.
- Respuesta: clave en claro, `token_type=Bearer`, alcance `merchant_store_admin` y caducidad. Varios logins pueden emitir varias claves vigentes.
- Emisión con `res.users.apikeys._generate` y alcance `merchant_store_admin`. `api_key_duration` de 90 días en `group_merchant_store_api`.
- Decorador propio de auth Bearer: valida ese alcance, exige cuenta API y deja `request.env` en ese usuario, sin `sudo()` de catálogo. Rechaza Bearer de dispositivo y clave global de un usuario que no es cuenta API. 404 si Comercios está apagado.
- Override de `_check_credentials`: la cuenta API no autentica login web (`interactive=True`). El login de administración usa un entorno propio para comprobar la contraseña.
- Override de `_rpc_api_keys_only`: XML-RPC/JSON-RPC con la contraseña de la cuenta API se rechazan. Una clave de alcance `merchant_store_admin` no autentica `/json/2`.
- Tests de login, alcance de la clave, rechazo web/JSON-2/RPC, Bearer de dispositivo y Comercios apagado.
- Versión de `merchant_store` y registro de controlador, esquemas y tests.

## Fuera de este punto

Resolución HTTP de `merchant_id`. CRUD de productos, variantes, precios y pedidos (puntos 4–7). OpenAPI de administración y prompt (punto 8). Logout o revocación por API. Alta de responsables por API. Rutas de cliente, checkout y Tienda Apk.

## Decisiones e invariantes que aplica

- Login + clave de alcance `merchant_store_admin`; nunca `rpc` ni clave global.
- Cuentas solo API; el usuario de API no tiene `base.group_user` ni `base.group_portal`.
- REST propio, no JSON-2: JSON-2 expondría métodos públicos del ORM.
- El Bearer de dispositivo de la API de cliente no sirve en estas rutas.
- Tenancy: la compañía sale del usuario. El slug de Tienda Apk no autentica a este responsable. Si Comercios está apagado, 404.
- Operaciones de negocio con el `env` del usuario autenticado, para que las `ir.rule` del punto 2 apliquen.

## Comprobación

- Login correcto devuelve clave; la clave valida alcance `merchant_store_admin` y no alcance `rpc`.
- Login de personal interno o contraseña mala: 401.
- `/web/login` y `/web/session/authenticate` rechazan la cuenta API.
- `/json/2` con la clave de alcance: no autentica.
- XML-RPC/`authenticate` con la contraseña de la cuenta API: falla.
- Bearer de dispositivo en una comprobación de alcance admin: falla.
- Comercios apagado en la compañía: 404.
- `./own_modules/scripts/run_tests.sh merchant_store --tags '/merchant_store:TestMerchantStoreApiLogin'`
- `./own_modules/scripts/run_tests.sh merchant_store`
