"""Cliente de la API REST de TechSolutions.

El frontend ya no abre SQLite ni conoce el esquema PostgreSQL: todas las
operaciones pasan por la API. El token de sesión que entrega la API se guarda
en la cookie HttpOnly del navegador y se reenvía como Bearer.
"""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

DEFAULT_API = os.environ.get("TECHSOLUTIONS_API", "http://127.0.0.1:8001")
TIMEOUT = float(os.environ.get("TECHSOLUTIONS_API_TIMEOUT", "10"))


class ApiError(Exception):
    """Error devuelto por la API con un mensaje apto para el usuario."""

    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


class ApiConnectionError(ApiError):
    """La API no está disponible o no respondió a tiempo."""

    def __init__(self, mensaje="No se pudo conectar con la API REST de TechSolutions."):
        super().__init__(503, mensaje)


class ApiClient:
    def __init__(self, base_url=DEFAULT_API, token=""):
        self.origin = base_url.rstrip("/")
        self.base = self.origin if self.origin.endswith("/api") else self.origin + "/api"
        self.token = token

    def con_token(self, token):
        return ApiClient(self.origin, token)

    def _request(self, method, path, body=None, query=None):
        url = self.base + path
        if query:
            limpio = {k: v for k, v in query.items() if v not in (None, "")}
            if limpio:
                url += "?" + urlencode(limpio)
        datos = None if body is None else json.dumps(body).encode("utf-8")
        peticion = Request(url, data=datos, method=method)
        peticion.add_header("Accept", "application/json")
        if datos is not None:
            peticion.add_header("Content-Type", "application/json; charset=utf-8")
        if self.token:
            peticion.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urlopen(peticion, timeout=TIMEOUT) as respuesta:
                if respuesta.status == 204:
                    return None
                contenido = respuesta.read().decode("utf-8")
                return json.loads(contenido) if contenido else {}
        except HTTPError as exc:
            try:
                carga = json.loads(exc.read().decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                carga = {}
            mensaje = (carga.get("error") or {}).get("mensaje") or f"Error HTTP {exc.code}."
            raise ApiError(exc.code, mensaje) from None
        except (URLError, TimeoutError) as exc:
            raise ApiConnectionError() from exc

    # -- Autenticación -----------------------------------------------------
    def login(self, usuario, password):
        return self._request(
            "POST", "/auth/login", {"usuario": usuario, "password": password}
        )

    def me(self):
        return self._request("GET", "/auth/me")

    def logout(self):
        return self._request("POST", "/auth/logout")

    # -- Catálogo e inventario --------------------------------------------
    def catalogo(self, q="", pagina=1):
        return self._request("GET", "/catalogo", query={"q": q, "pagina": pagina})

    def actualizar_inventario(self, sku, stock, minimo):
        return self._request(
            "PATCH",
            f"/inventario/{quote(str(sku), safe='')}",
            {"stock": int(stock), "minimo": int(minimo)},
        )

    # -- Pedidos -----------------------------------------------------------
    def pedidos(self):
        return self._request("GET", "/pedidos")

    def crear_pedido(self, sku, cantidad):
        return self._request(
            "POST", "/pedidos", {"sku": sku, "cantidad": int(cantidad)}
        )

    def accion_pedido(self, pedido_id, accion, **datos):
        cuerpo = {"accion": accion}
        cuerpo.update({k: v for k, v in datos.items() if v is not None})
        return self._request("POST", f"/pedidos/{int(pedido_id)}/acciones", cuerpo)

    # -- Notificaciones, reportes y configuración -------------------------
    def notificaciones(self):
        return self._request("GET", "/notificaciones")

    def reportes(self):
        return self._request("GET", "/reportes/ventas")

    def configuracion(self):
        return self._request("GET", "/configuracion")

    def guardar_configuracion(self, modo, parametro, pasarelas):
        return self._request(
            "PUT",
            "/configuracion",
            {"modo": modo, "parametro": int(parametro), "pasarelas": pasarelas},
        )


class Users:
    """Fachada de sesión usada por app.py (misma interfaz que la versión SQLite)."""

    def __init__(self, api):
        self.api = api

    def login(self, name, password):
        return self.api.login(name.strip().lower(), password)["token"]

    def current(self, token):
        if not token:
            return None
        try:
            usuario = self.api.con_token(token).me()["usuario"]
        except ApiError as exc:
            if exc.status == 401:
                return None
            raise
        return {"name": usuario["username"], "role": usuario["rol"]}

    def logout(self, token):
        if not token:
            return
        try:
            self.api.con_token(token).logout()
        except ApiError as exc:
            if exc.status != 401:
                raise


class Operations:
    """Fachada de operaciones usada por app.py."""

    def __init__(self, api):
        self.api = api
        self._config = None

    def configuracion(self, refrescar=False):
        if self._config is None or refrescar:
            self._config = self.api.configuracion()
        return self._config

    def config(self, key):
        configuracion = self.configuracion()
        if key == "price":
            return configuracion["precio"]["modo"]
        if key == "parameter":
            return str(configuracion["precio"]["parametro"])
        return "1" if configuracion.get("pasarelas", {}).get(key) else "0"

    def inventory(self, sku, stock, minimum):
        self.api.actualizar_inventario(sku, stock, minimum)

    def configure(self, fields):
        pasarelas = {name: name in fields for name in ("PayPal", "Yape", "Plin")}
        self.api.guardar_configuracion(
            fields["mode"], int(fields["parameter"]), pasarelas
        )
        self._config = None

    def execute(self, action, fields):
        if action == "Crear":
            pedido = self.api.crear_pedido(fields["sku"], fields["qty"])["pedido"]
            return _Referencia(pedido["id"])
        datos = {}
        if action == "Procesar":
            datos["pasarela"] = fields["gateway"]
        elif action == "Descontar":
            datos["porcentaje"] = int(fields["percent"])
        if action not in {"Procesar", "Descontar", "Cancelar", "Deshacer"}:
            raise ValueError("Acción desconocida.")
        pedido = self.api.accion_pedido(fields["id"], action, **datos)["pedido"]
        return _Referencia(pedido["id"])


class _Referencia:
    """Resultado mínimo que app.py necesita para mostrar el número de pedido."""

    def __init__(self, pedido_id):
        self.id = pedido_id
