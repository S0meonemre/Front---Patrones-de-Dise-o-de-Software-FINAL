# TechSolutions — Frontend web

Interfaz web académica para gestionar catálogo, inventario, pedidos, pagos simulados y reportes de ventas de una pyme. Moneda PEN. Está escrita en **Python 3.11 o superior** con la biblioteca estándar y **ya no usa SQLite**: consume la API REST de `TechSolutions- backend`, que a su vez trabaja contra PostgreSQL.

```text
Navegador  →  app.py (WSGI)  →  API REST  →  PostgreSQL
```

El frontend no conoce el esquema de la base, no recibe la cadena de conexión y no ejecuta SQL.

## Requisitos

- Python 3.11 o superior.
- La API de `TechSolutions- backend` en ejecución (real con PostgreSQL o demo con PGlite).
- No se requieren paquetes de terceros.

## Ejecutar

1. Arranca la API siguiendo `TechSolutions- backend/README.md`:

   ```powershell
   # Opción A: PostgreSQL real
   $env:DATABASE_URL = "postgresql://techsolutions_app:CambiarClaveLocal_2026%21@127.0.0.1:5432/techsolutions_db"
   npm start --prefix "TechSolutions- backend"

   # Opción B: demo sin PostgreSQL (en otra terminal, primero la base)
   $env:PGLITE_PORT = "55432"
   npm run demo:db --prefix "TechSolutions- backend"
   $env:DATABASE_URL = "postgresql://postgres@127.0.0.1:55432/postgres"
   $env:PORT = "8001"
   npm start --prefix "TechSolutions- backend"
   ```

2. Arranca la interfaz:

   ```powershell
   python "TechSolutions- front/src/app.py" --port 8000 --api http://127.0.0.1:8001
   ```

Abre http://127.0.0.1:8000. El servidor se vincula a la interfaz local. Opciones útiles:

| Opción / variable | Valor por defecto | Uso |
| --- | --- | --- |
| `--port` | `8000` | Puerto de la interfaz. |
| `--api` | `http://127.0.0.1:8001` | URL base de la API. |
| `TECHSOLUTIONS_API` | `http://127.0.0.1:8001` | Alternativa a `--api` por variable de entorno. |
| `TECHSOLUTIONS_API_TIMEOUT` | `10` | Segundos de espera antes de marcar la API como no disponible. |

## Usuarios de demostración

Contraseña de todos los perfiles: `Demo2026!`.

| Usuario | Perfil | Permisos de demostración |
| --- | --- | --- |
| admin | Administrador | Configuración, inventario y operaciones de pedidos |
| gerente | Gerente | Inventario, pedidos, alertas y reportes |
| contador | Contador | Reportes |
| compras | Compras | Inventario y alertas |
| ventas | Ventas | Operaciones de pedidos |

Los permisos se validan dos veces: la interfaz oculta rutas y la API rechaza la operación con `403` si el rol no corresponde.

## Probar

```powershell
python -m unittest discover -s "TechSolutions- front/tests" -v
```

Resultado esperado: **16 pruebas aprobadas**. Las pruebas usan `tests/fake_api.py`, un stub HTTP del contrato REST, y levantan la aplicación WSGI con un puerto efímero. No necesitan Node, PostgreSQL ni `psql`, y no modifican la base de la demostración.

| Archivo | Cobertura |
| --- | --- |
| `tests/test_platform.py` | Cliente REST y recorrido HTTP: login, sesión, catálogo, inventario, pedido con descuento y pago, deshacer, alertas, reportes, configuración y permisos. |
| `tests/fake_api.py` | API en memoria que reproduce tokens, roles, céntimos, estados y errores del backend. |

El backend se valida por separado con `npm test --prefix "TechSolutions- backend"` (28 pruebas).

> En PowerShell es normal que `python -m unittest` muestre trazas rojas de `stderr` aunque termine en `OK`; el resultado real es la línea final `OK`.

## Demostración sugerida

1. Entra como `gerente` y busca `TEC-006`. Crea un pedido de cuatro unidades. En una base recién inicializada hay ocho unidades y el mínimo es cinco.
2. Aplica 10 % de descuento al pedido. Procésalo con Yape. El total es S/ 251.64 y se genera una referencia simulada.
3. Abre Alertas y Reportes. Confirma stock cuatro, alerta para Gerencia y Compras e ingreso por el pedido. Deshaz el procesamiento desde Pedidos y verifica el retorno a Pendiente y la restitución del stock.
4. Entra como `admin` y configura pasarelas y la estrategia de precios. Cambia a `ventas` y comprueba que se rechaza el acceso directo a `/reports` y `/settings`.
5. Recorre las páginas del catálogo y prueba una búsqueda sin resultados.

## Estructura

- `src/app.py` — aplicación WSGI: rutas, cookies, autorización por operación y vistas HTML.
- `src/service.py` — cliente REST (`ApiClient`) y fachadas `Users` / `Operations` que consume `app.py`.
- `src/domain.py` — etiquetas de presentación (`GATEWAYS`, `PRICES`); la lógica de dominio vive en el backend.
- `src/style.css` — estilos responsive.
- `tests/test_platform.py` — pruebas del cliente REST y del recorrido WSGI.
- `tests/fake_api.py` — servidor HTTP de prueba con el contrato de la API.
- `docs/` — trazabilidad de patrones y protocolo de usabilidad.

## Alcance de la demostración

El catálogo contiene datos de muestra. Los adaptadores del backend representan proveedores locales simulados; no se usan credenciales reales. El pago registrado se revierte con `Deshacer` y el historial conserva el evento. Las alertas son históricas y permanecen disponibles tras la reposición. Los pedidos conservan el precio unitario cotizado al crearse y admiten un descuento adicional mientras están pendientes. El factor dinámico es configurable por demanda o temporada. Los importes viajan en céntimos y se muestran como `S/ 0.00`.

## Diseño

Prototipo de Figma: https://www.figma.com/proto/p4m5OlwhBZceVLSxTOdmG8?node-id=2-4
