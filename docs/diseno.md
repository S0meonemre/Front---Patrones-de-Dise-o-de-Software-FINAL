# Diseño y trazabilidad

La lógica de dominio y los patrones viven en el backend REST (`TechSolutions- backend/src`). El frontend Python (`TechSolutions- front/src/app.py`) actúa como controlador de presentación: recibe formularios, llama a la API y renderiza HTML. La base PostgreSQL solo persiste estado; no ejecuta reglas de negocio.

| RF | Patrón | Participantes y comportamiento |
| --- | --- | --- |
| 1–2 | **Adapter** | `order-service.js` conoce `adaptadorPara(codigo).cobrar(...)`. `PayPalAdapter`, `YapeAdapter` y `PlinAdapter` traducen el cobro simulado a una referencia `PP-`, `YA-` o `PL-`. La pasarela habilitada se valida antes de cobrar. |
| 3–4 | **Proxy** | `ProxyReportes` comprueba el rol (`GERENTE` o `CONTADOR`) antes de ejecutar `leerReporteVentas`. La ruta `/api/reportes/ventas` delega en el proxy; el frontend nunca decide el acceso. |
| 5–6 | **Observer** | `ObservadorStockBajo` detecta el cruce hacia stock bajo y `inventory-service.js` / `order-service.js` insertan notificaciones para los usuarios activos con rol `GERENTE` o `COMPRAS`. |
| 7–8 | **Command y Memento** | `InvocadorComandos` ejecuta `PROCESAR`, `APLICAR_DESCUENTO`, `CANCELAR` y `DESHACER`. Antes de cada acción con efecto, `MementoPedido.capturar` guarda `snapshots_pedidos`; `DESHACER` restaura el último snapshot y marca `historial_pedidos.deshecho`. |
| 9–10 | **Strategy** | `EstrategiaEstandar`, `EstrategiaDescuento` y `EstrategiaDinamica` implementan `cotizar`. `crearPedido` lee la configuración vigente y congela el precio unitario del pedido; el catálogo expone `price_quoted`. |
| 11–12 | **Iterator** | `listarCatalogo` construye un `IteradorCatalogo` con los resultados y aplica búsqueda, orden y paginación sin exponer el cursor SQL. `app.py` solo consume la página ya serializada. |

## GRASP

- **Controlador.** `app.py` recibe los eventos de las rutas y delega en `Users`, `Operations` o `ApiClient`; `app.js` enruta y delega en los servicios.
- **Experto en información.** `order-service.js` conoce cantidades, precio, descuento y total; `MementoPedido` conoce qué estado debe guardar.
- **Creador.** `MementoPedido` instancia el snapshot con los campos del pedido; `order-service.js` crea el pedido y su línea.
- **Alta cohesión.** `auth-service.js` gestiona sesiones, `catalog-service.js` el catálogo, `report-service.js` el reporte y `ProxyReportes` la autorización.
- **Bajo acoplamiento e indirección.** `AdaptadorPasarela` y `ObservadorStockBajo` exponen contratos estables; se añaden pasarelas o canales sin tocar los consumidores.
- **Polimorfismo.** Pasarelas, estrategias y comandos se resuelven con objetos intercambiables.
- **Fabricación pura.** `withTransaction` y `InvocadorComandos` ofrecen invocación y persistencia transaccional sin mezclar el dominio con HTTP.
- **Variaciones protegidas.** Los adaptadores encapsulan proveedores y las estrategias aíslan las fórmulas de precio.

## UML de clases

```mermaid
classDiagram
    direction LR
    class Controller {
        +catalog()
        +orders()
        +alerts()
        +reports()
        +settings()
    }
    class ApiClient {
        +login()
        +catalogo()
        +crear_pedido()
        +accion_pedido()
        +reportes()
        +configuracion()
    }
    class Operations {
        +execute(action, fields)
        +inventory()
        +configure()
    }
    class Users {
        +login()
        +current()
        +logout()
    }
    class ExpressApp {
        +rutas /api
        +exigirRol()
    }
    class OrderService {
        +crearPedido()
        +ejecutarAccionPedido()
        +listarPedidos()
    }
    class InvocadorComandos {
        +ejecutar(nombre, contexto)
    }
    class MementoPedido {
        +capturar()
        +obtener()
    }
    class ProxyReportes {
        +leer(rol)
    }
    class ObservadorStockBajo {
        +notificarSiCruza()
    }
    class EstrategiaPrecio {
        +cotizar(centimos)
    }
    class IteradorCatalogo {
        +next()
        +map()
        +filter()
    }
    class PasarelaSimulada {
        +cobrar(datos)
    }

    Controller --> Operations
    Controller --> ApiClient
    Operations --> ApiClient
    Users --> ApiClient
    ApiClient ..> ExpressApp : HTTP + Bearer
    ExpressApp --> OrderService
    ExpressApp --> ProxyReportes
    ExpressApp --> IteradorCatalogo
    OrderService --> InvocadorComandos
    OrderService --> MementoPedido
    OrderService --> ObservadorStockBajo
    OrderService --> EstrategiaPrecio
    OrderService --> PasarelaSimulada
    ProxyReportes --> OrderService : carga perezosa
```

El procesamiento y la reversión usan una transacción con bloqueo de fila (`FOR UPDATE`). Stock, pago, snapshot, historial y notificaciones se confirman juntos. Los proveedores simulados generan una referencia local; un proveedor real exigiría conciliar el cobro o reembolso con su propia confirmación remota.

## Responsabilidades por capa

| Capa | Responsabilidad |
| --- | --- |
| PostgreSQL | Integridad, restricciones, triggers, snapshots e historial. |
| Backend Node | Autenticación, roles, patrones, reglas de negocio, transacciones y mapeo de etiquetas. |
| Frontend Python | Formularios, cookies, navegación, permisos de presentación y HTML. |
| Navegador | Interacción y estilos responsive. |
