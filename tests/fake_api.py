"""API REST simulada para probar el frontend sin depender de Node/PostgreSQL.

Reproduce el contrato que consume ``service.py``: tokens opacos, catálogo en
céntimos, pedidos con estados y deshacer, alertas, reportes y configuración.
Las pruebas del backend validan el comportamiento real contra PostgreSQL; este
stub aísla la capa web Python.
"""

import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

PASSWORD = "Demo2026!"
ROLES = {
    "admin": ("Administrador", "ADMINISTRADOR"),
    "gerente": ("Gerente", "GERENTE"),
    "contador": ("Contador", "CONTADOR"),
    "compras": ("Compras", "COMPRAS"),
    "ventas": ("Ventas", "VENTAS"),
}
GATEWAY_PREFIX = {"PayPal": "PP", "Yape": "YA", "Plin": "PL"}


def _producto(sku, nombre, precio, stock, minimo):
    return {
        "sku": sku,
        "name": nombre,
        "price": precio,
        "stock": stock,
        "minimum": minimo,
    }


class State:
    def __init__(self):
        self.reset()

    def reset(self):
        self.products = {
            "TEC-006": _producto("TEC-006", "Mouse inalámbrico", 6990, 8, 5),
            "TEC-009": _producto("TEC-009", "Webcam Full HD", 12990, 4, 5),
            "TEC-001": _producto("TEC-001", "Audífonos Bluetooth", 8990, 20, 5),
        }
        self.orders = []
        self.history = []
        self.notifications = []
        self.tokens = {}
        self.next_order = 1
        self.config = {
            "empresa": "TechSolutions",
            "moneda": "PEN",
            "precio": {"modo": "Estándar", "tipo": "ESTANDAR", "parametro": 0},
            "pasarelas": {"PayPal": True, "Yape": True, "Plin": True},
        }

    # -- Utilidades ------------------------------------------------------
    def usuario(self, username):
        rol, codigo = ROLES[username]
        return {
            "id": list(ROLES).index(username) + 1,
            "username": username,
            "nombre": username.title(),
            "rol": rol,
            "rol_codigo": codigo,
        }

    def cotizar(self, centimos):
        tipo = self.config["precio"]["tipo"]
        parametro = self.config["precio"]["parametro"]
        if tipo == "DESCUENTO_PORCENTUAL":
            return (centimos * (100 - parametro) + 50) // 100
        if tipo == "DINAMICO":
            return (centimos * (100 + parametro) + 50) // 100
        return centimos

    def _serializar_producto(self, producto):
        return {
            **producto,
            "price_quoted": self.cotizar(producto["price"]),
            "stock_bajo": producto["stock"] < producto["minimum"],
        }

    def _serializar_pedido(self, pedido):
        return {
            **pedido,
            "discount": pedido["discount"],
            "puede_deshacer": bool(pedido["snapshots"]),
        }

    def _notificar_stock(self, producto, anterior):
        if producto["stock"] < producto["minimum"] and anterior >= producto["minimum"]:
            self.notifications.insert(
                0,
                {
                    "id": len(self.notifications) + 1,
                    "tipo": "STOCK_BAJO",
                    "mensaje": (
                        f"{producto['name']}: quedan {producto['stock']} unidades "
                        f"(mínimo {producto['minimum']})."
                    ),
                    "sku": producto["sku"],
                    "leida": False,
                },
            )

    def _snapshot(self, pedido):
        producto = self.products[pedido["sku"]]
        pedido["snapshots"].append(
            {
                "status": pedido["status"],
                "total": pedido["total"],
                "discount": pedido["discount"],
                "receipt": pedido["receipt"],
                "stock": producto["stock"],
            }
        )

    def _historial(self, pedido, accion):
        self.history.insert(
            0,
            {
                "order_id": pedido["id"],
                "action": accion,
                "at": "2026-12-02 12:00:00",
            },
        )


class _Handler(BaseHTTPRequestHandler):
    server_version = "FakeTechSolutions/1.0"

    def log_message(self, *_args):
        pass

    # -- Respuestas ------------------------------------------------------
    def _json(self, status, payload=None):
        cuerpo = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        if cuerpo:
            self.wfile.write(cuerpo)

    def _error(self, status, codigo, mensaje):
        self._json(status, {"error": {"codigo": codigo, "mensaje": mensaje}})

    def _cuerpo(self):
        largo = int(self.headers.get("Content-Length") or 0)
        if not largo:
            return {}
        try:
            return json.loads(self.rfile.read(largo).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def _sesion(self):
        cabecera = self.headers.get("Authorization", "")
        if not cabecera.startswith("Bearer "):
            return None
        return self.server.state.tokens.get(cabecera[7:])

    def _exigir(self, roles=None):
        usuario = self._sesion()
        if not usuario:
            self._error(401, "NO_AUTORIZADO", "Inicia sesión para continuar.")
            return None
        if roles and usuario["rol_codigo"] not in roles:
            self._error(403, "PROHIBIDO", "Tu perfil no tiene permiso para esta operación.")
            return None
        return usuario

    # -- Enrutamiento ----------------------------------------------------
    def do_GET(self):
        partes = urlsplit(self.path)
        ruta = partes.path
        query = parse_qs(partes.query)
        estado = self.server.state

        if ruta == "/api/salud":
            return self._json(200, {"estado": "ok"})

        if ruta == "/api/auth/me":
            usuario = self._exigir()
            if usuario:
                self._json(200, {"usuario": usuario})
            return

        if ruta == "/api/catalogo":
            if not self._exigir():
                return
            busqueda = (query.get("q") or [""])[0].strip().lower()
            productos = [
                estado._serializar_producto(p)
                for p in estado.products.values()
                if busqueda in p["name"].lower() or busqueda in p["sku"].lower()
            ]
            tamano = 6
            pagina = max(1, int((query.get("pagina") or ["1"])[0]))
            paginas = max(1, (len(productos) + tamano - 1) // tamano)
            inicio = (pagina - 1) * tamano
            return self._json(
                200,
                {
                    "items": productos[inicio : inicio + tamano],
                    "pagina": pagina,
                    "paginas": paginas,
                    "total": len(productos),
                    "stats": {
                        "productos": len(estado.products),
                        "unidades": sum(p["stock"] for p in estado.products.values()),
                        "bajo_minimo": sum(
                            p["stock"] < p["minimum"] for p in estado.products.values()
                        ),
                    },
                },
            )

        if ruta == "/api/pedidos":
            if not self._exigir():
                return
            return self._json(
                200,
                {
                    "pedidos": [
                        estado._serializar_pedido(p)
                        for p in sorted(estado.orders, key=lambda o: o["id"], reverse=True)
                    ],
                    "historial": estado.history[:50],
                },
            )

        if ruta == "/api/notificaciones":
            if not self._exigir({"GERENTE", "COMPRAS"}):
                return
            return self._json(200, {"notificaciones": estado.notifications})

        if ruta == "/api/reportes/ventas":
            if not self._exigir({"GERENTE", "CONTADOR"}):
                return
            completados = [p for p in estado.orders if p["status"] == "Procesado"]
            total = sum(p["total"] for p in completados)
            return self._json(
                200,
                {
                    "pedidos": [
                        {
                            "id": p["id"],
                            "sku": p["sku"],
                            "qty": p["qty"],
                            "total": p["total"],
                            "receipt": p["receipt"],
                        }
                        for p in completados
                    ],
                    "total": total,
                    "cantidad": len(completados),
                    "moneda": "PEN",
                },
            )

        if ruta == "/api/configuracion":
            if not self._exigir():
                return
            return self._json(200, estado.config)

        if ruta == "/api/pasarelas":
            if not self._exigir():
                return
            return self._json(
                200,
                {
                    "pasarelas": [
                        {"codigo": nombre.upper(), "habilitada": valor, "modo_pruebas": True}
                        for nombre, valor in estado.config["pasarelas"].items()
                    ]
                },
            )

        self._error(404, "NO_ENCONTRADO", "Ruta no encontrada.")

    def do_POST(self):
        ruta = urlsplit(self.path).path
        estado = self.server.state
        datos = self._cuerpo()

        if ruta == "/api/auth/login":
            usuario = str(datos.get("usuario", "")).strip().lower()
            if usuario not in ROLES or datos.get("password") != PASSWORD:
                return self._error(
                    401, "NO_AUTORIZADO", "Usuario o contraseña incorrectos."
                )
            token = "tok-" + secrets.token_urlsafe(12)
            estado.tokens[token] = estado.usuario(usuario)
            return self._json(200, {"token": token, "usuario": estado.tokens[token]})

        if ruta == "/api/auth/logout":
            if not self._exigir():
                return
            cabecera = self.headers.get("Authorization", "")
            estado.tokens.pop(cabecera[7:], None)
            return self._json(204)

        if ruta == "/api/pedidos":
            usuario = self._exigir({"ADMINISTRADOR", "GERENTE", "VENTAS"})
            if not usuario:
                return
            producto = estado.products.get(str(datos.get("sku", "")).upper())
            if not producto:
                return self._error(404, "NO_ENCONTRADO", "Producto inexistente o inactivo.")
            cantidad = int(datos.get("cantidad", 0))
            if cantidad < 1:
                return self._error(400, "DATOS_INVALIDOS", "La cantidad debe ser mayor que cero.")
            if cantidad > producto["stock"]:
                return self._error(409, "STOCK_INSUFICIENTE", "Cantidad fuera del stock disponible.")
            unitario = estado.cotizar(producto["price"])
            pedido = {
                "id": estado.next_order,
                "numero": f"PED-2026-{estado.next_order:04d}",
                "sku": producto["sku"],
                "name": producto["name"],
                "qty": cantidad,
                "unit": unitario,
                "subtotal": unitario * cantidad,
                "discount": 0,
                "total": unitario * cantidad,
                "status": "Pendiente",
                "estado": "PENDIENTE",
                "receipt": "",
                "snapshots": [],
            }
            estado.next_order += 1
            estado.orders.append(pedido)
            estado._historial(pedido, "Crear")
            return self._json(201, {"pedido": estado._serializar_pedido(pedido)})

        coincidencia = re.fullmatch(r"/api/pedidos/(\d+)/acciones", ruta)
        if coincidencia:
            if not self._exigir({"ADMINISTRADOR", "GERENTE", "VENTAS"}):
                return
            pedido = next(
                (p for p in estado.orders if p["id"] == int(coincidencia.group(1))),
                None,
            )
            if not pedido:
                return self._error(404, "NO_ENCONTRADO", "Pedido inexistente.")
            accion = str(datos.get("accion", "")).strip().upper()
            producto = estado.products[pedido["sku"]]

            if accion == "PROCESAR":
                if pedido["status"] != "Pendiente":
                    return self._error(409, "ESTADO_INVALIDO", "El pedido debe estar pendiente.")
                pasarela = datos.get("pasarela", "")
                if not estado.config["pasarelas"].get(pasarela):
                    return self._error(
                        409, "PASARELA_DESHABILITADA", "La pasarela seleccionada está deshabilitada."
                    )
                if producto["stock"] < pedido["qty"]:
                    return self._error(409, "STOCK_INSUFICIENTE", "Stock insuficiente.")
                estado._snapshot(pedido)
                anterior = producto["stock"]
                producto["stock"] -= pedido["qty"]
                pedido["status"] = "Procesado"
                pedido["estado"] = "COMPLETADO"
                pedido["receipt"] = f"{GATEWAY_PREFIX[pasarela]}-{secrets.token_hex(5).upper()}"
                estado._notificar_stock(producto, anterior)
                estado._historial(pedido, "Procesar")
                return self._json(200, {"pedido": estado._serializar_pedido(pedido)})

            if accion == "DESCONTAR":
                if pedido["status"] != "Pendiente":
                    return self._error(409, "ESTADO_INVALIDO", "El pedido debe estar pendiente.")
                porcentaje = int(datos.get("porcentaje", 0))
                if not 0 <= porcentaje <= 90:
                    return self._error(400, "DATOS_INVALIDOS", "El descuento debe estar entre 0 y 90%.")
                estado._snapshot(pedido)
                pedido["discount"] = porcentaje
                pedido["total"] = pedido["subtotal"] - (
                    pedido["subtotal"] * porcentaje + 50
                ) // 100
                estado._historial(pedido, "Descontar")
                return self._json(200, {"pedido": estado._serializar_pedido(pedido)})

            if accion == "CANCELAR":
                if pedido["status"] != "Pendiente":
                    return self._error(409, "ESTADO_INVALIDO", "El pedido debe estar pendiente.")
                estado._snapshot(pedido)
                pedido["status"] = "Cancelado"
                pedido["estado"] = "CANCELADO"
                estado._historial(pedido, "Cancelar")
                return self._json(200, {"pedido": estado._serializar_pedido(pedido)})

            if accion in {"DESHACER", "RESTAURAR"}:
                if not pedido["snapshots"]:
                    return self._error(
                        409, "NADA_QUE_DESHACER", "El pedido ya está en su estado inicial."
                    )
                estado_previo = pedido["snapshots"].pop()
                pedido.update(
                    status=estado_previo["status"],
                    total=estado_previo["total"],
                    discount=estado_previo["discount"],
                    receipt=estado_previo["receipt"],
                )
                pedido["estado"] = {
                    "Pendiente": "PENDIENTE",
                    "Procesado": "COMPLETADO",
                    "Cancelado": "CANCELADO",
                }[pedido["status"]]
                producto["stock"] = estado_previo["stock"]
                estado._historial(pedido, "Deshacer")
                return self._json(200, {"pedido": estado._serializar_pedido(pedido)})

            return self._error(400, "DATOS_INVALIDOS", f"Acción desconocida: {accion}.")

        self._error(404, "NO_ENCONTRADO", "Ruta no encontrada.")

    def do_PATCH(self):
        ruta = urlsplit(self.path).path
        estado = self.server.state
        if not self._exigir({"ADMINISTRADOR", "GERENTE", "COMPRAS"}):
            return
        coincidencia = re.fullmatch(r"/api/inventario/([^/]+)", ruta)
        if not coincidencia:
            return self._error(404, "NO_ENCONTRADO", "Ruta no encontrada.")
        producto = estado.products.get(coincidencia.group(1).upper())
        if not producto:
            return self._error(404, "NO_ENCONTRADO", "Producto inexistente.")
        datos = self._cuerpo()
        anterior = producto["stock"]
        producto["stock"] = int(datos.get("stock", producto["stock"]))
        producto["minimum"] = int(datos.get("minimo", producto["minimum"]))
        estado._notificar_stock(producto, anterior)
        return self._json(200, {"producto": estado._serializar_producto(producto)})

    def do_PUT(self):
        ruta = urlsplit(self.path).path
        estado = self.server.state
        if ruta != "/api/configuracion":
            return self._error(404, "NO_ENCONTRADO", "Ruta no encontrada.")
        if not self._exigir({"ADMINISTRADOR"}):
            return
        datos = self._cuerpo()
        modo = str(datos.get("modo", "Estándar"))
        equivalencias = {
            "Estándar": "ESTANDAR",
            "Descuento": "DESCUENTO_PORCENTUAL",
            "Dinámico": "DINAMICO",
        }
        tipo = equivalencias.get(modo)
        if not tipo:
            return self._error(400, "DATOS_INVALIDOS", f"Estrategia desconocida: {modo}.")
        parametro = int(datos.get("parametro", 0))
        if tipo == "ESTANDAR":
            parametro = 0
        estado.config["precio"] = {
            "modo": modo if tipo != "ESTANDAR" else "Estándar",
            "tipo": tipo,
            "parametro": parametro,
        }
        for nombre, habilitada in (datos.get("pasarelas") or {}).items():
            if nombre in estado.config["pasarelas"]:
                estado.config["pasarelas"][nombre] = bool(habilitada)
        return self._json(200, estado.config)


class FakeApiServer:
    """Servidor HTTP en un hilo, escuchando en un puerto efímero."""

    def __init__(self):
        self.state = State()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.state = self.state
        self.thread = Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self):
        host, puerto = self.httpd.server_address
        return f"http://{host}:{puerto}"

    def reset(self):
        self.state.reset()

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        if self.thread.is_alive():
            self.thread.join(timeout=5)
