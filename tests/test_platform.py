"""Pruebas del frontend: cliente REST y recorrido HTTP de la interfaz WSGI.

Las pruebas no necesitan PostgreSQL ni Node: ``fake_api.py`` implementa el
contrato de la API en memoria. El backend real se valida por separado con
``npm test`` contra PGlite/PostgreSQL.
"""

import http.cookiejar
import sys
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from wsgiref.simple_server import WSGIRequestHandler, make_server

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import application  # noqa: E402
from fake_api import FakeApiServer  # noqa: E402
from service import ApiClient, ApiConnectionError, ApiError, Operations, Users  # noqa: E402


class _HandlerSilencioso(WSGIRequestHandler):
    """Evita que el servidor de pruebas llene la salida con cada petición."""

    def log_message(self, *_args):
        pass


class ApiClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = FakeApiServer().start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.stop()

    def setUp(self):
        self.servidor.reset()
        self.api = ApiClient(self.servidor.url)

    def test_login_y_sesion(self):
        users = Users(self.api)
        token = users.login("Gerente", "Demo2026!")
        self.assertTrue(token)
        self.assertEqual(
            users.current(token), {"name": "gerente", "role": "Gerente"}
        )
        users.logout(token)
        self.assertIsNone(users.current(token))

    def test_credenciales_invalidas(self):
        with self.assertRaises(ApiError) as contexto:
            self.api.login("gerente", "incorrecta")
        self.assertEqual(contexto.exception.status, 401)
        self.assertIn("incorrectos", contexto.exception.mensaje)

    def test_token_invalido_no_rompe_la_sesion(self):
        self.assertIsNone(Users(self.api).current("token-falso"))

    def test_catalogo_en_centimos(self):
        token = Users(self.api).login("gerente", "Demo2026!")
        cliente = self.api.con_token(token)

        datos = cliente.catalogo("TEC-006")
        self.assertEqual(datos["total"], 1)
        producto = datos["items"][0]
        self.assertEqual(producto["sku"], "TEC-006")
        self.assertEqual(producto["price"], 6990)
        self.assertEqual(producto["stock"], 8)

        todos = cliente.catalogo()
        self.assertEqual(todos["stats"]["productos"], 3)
        self.assertEqual(todos["paginas"], 1)

    def test_inventario_y_configuracion(self):
        token = Users(self.api).login("compras", "Demo2026!")
        ops = Operations(self.api.con_token(token))
        ops.inventory("TEC-009", 6, 5)
        self.assertEqual(self.servidor.state.products["TEC-009"]["stock"], 6)

    def test_flujo_de_pedido_y_deshacer(self):
        token = Users(self.api).login("gerente", "Demo2026!")
        ops = Operations(self.api.con_token(token))

        referencia = ops.execute("Crear", {"sku": "TEC-006", "qty": "4"})
        self.assertIsInstance(referencia.id, int)

        ops.execute("Descontar", {"id": referencia.id, "percent": "10"})
        pedido = ops.api.pedidos()["pedidos"][0]
        self.assertEqual(pedido["total"], 25164)

        ops.execute("Procesar", {"id": referencia.id, "gateway": "Yape"})
        pedido = ops.api.pedidos()["pedidos"][0]
        self.assertEqual(pedido["status"], "Procesado")
        self.assertTrue(pedido["receipt"].startswith("YA-"))
        self.assertEqual(ops.api.pedidos()["pedidos"][0]["qty"], 4)

        reporte = ops.api.reportes()
        self.assertEqual(reporte["total"], 25164)
        self.assertEqual(reporte["cantidad"], 1)

        ops.execute("Deshacer", {"id": referencia.id})
        pedido = ops.api.pedidos()["pedidos"][0]
        self.assertEqual(pedido["status"], "Pendiente")
        self.assertEqual(pedido["total"], 25164)
        self.assertEqual(ops.api.reportes()["total"], 0)

    def test_configuracion_aplica_estrategia(self):
        token = Users(self.api).login("admin", "Demo2026!")
        cliente = self.api.con_token(token)
        ops = Operations(cliente)

        ops.configure({"mode": "Descuento", "parameter": "10", "PayPal": "1"})
        self.assertEqual(ops.config("price"), "Descuento")
        self.assertEqual(ops.config("parameter"), "10")
        self.assertEqual(ops.config("Plin"), "0")

        referencia = ops.execute("Crear", {"sku": "TEC-006", "qty": "1"})
        pedido = cliente.pedidos()["pedidos"][0]
        self.assertEqual(pedido["id"], referencia.id)
        self.assertEqual(pedido["unit"], 6291)

    def test_configuracion_rechazada_para_gerente(self):
        token = Users(self.api).login("gerente", "Demo2026!")
        with self.assertRaises(ApiError) as contexto:
            Operations(self.api.con_token(token)).configure(
                {"mode": "Estándar", "parameter": "0", "Yape": "1"}
            )
        self.assertEqual(contexto.exception.status, 403)

    def test_api_no_disponible(self):
        cliente = ApiClient("http://127.0.0.1:1", token="x")
        with self.assertRaises(ApiConnectionError):
            cliente.me()


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = FakeApiServer().start()
        cls.wsgi = make_server(
            "127.0.0.1", 0, application(cls.api.url), handler_class=_HandlerSilencioso
        )
        cls.hilo = threading.Thread(target=cls.wsgi.serve_forever, daemon=True)
        cls.hilo.start()
        host, puerto = cls.wsgi.server_address
        cls.base = f"http://{host}:{puerto}"

    @classmethod
    def tearDownClass(cls):
        cls.wsgi.shutdown()
        cls.wsgi.server_close()
        if cls.hilo.is_alive():
            cls.hilo.join(timeout=5)
        cls.api.stop()

    def setUp(self):
        self.api.reset()
        self.jar = http.cookiejar.CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.jar))

    # -- Utilidades ------------------------------------------------------
    def pedir(self, ruta, campos=None, cabeceras=None):
        datos = None if campos is None else urlencode(campos).encode("utf-8")
        peticion = Request(self.base + ruta, data=datos, headers=cabeceras or {})
        try:
            respuesta = self.opener.open(peticion)
            return respuesta.status, respuesta.read().decode("utf-8")
        except HTTPError as error:
            return error.code, error.read().decode("utf-8")

    def entrar(self, usuario):
        estado, html = self.pedir(
            "/login", {"user": usuario, "password": "Demo2026!"}
        )
        self.assertEqual(estado, 200)
        self.assertIn("Inventario de productos", html)

    def test_catalogo_busqueda_y_pagina_vacia(self):
        self.entrar("gerente")
        _, html = self.pedir("/")
        self.assertIn("Catálogo", html)
        self.assertIn("TEC-006", html)
        self.assertIn("S/ 69.90", html)

        _, html = self.pedir("/?q=TEC-006")
        self.assertIn("Mouse inalámbrico", html)

        _, html = self.pedir("/?q=NO-EXISTE")
        self.assertIn("Sin coincidencias", html)

    def test_recorrido_de_pedido_desde_la_interfaz(self):
        self.entrar("gerente")

        _, html = self.pedir(
            "/orders", {"action": "Crear", "sku": "TEC-006", "qty": "4"}
        )
        self.assertIn("Pedido #1 actualizado", html)
        self.assertIn("Pendiente", html)

        _, html = self.pedir(
            "/orders", {"action": "Descontar", "id": "1", "percent": "10"}
        )
        self.assertIn("251.64", html)

        _, html = self.pedir(
            "/orders", {"action": "Procesar", "id": "1", "gateway": "Yape"}
        )
        self.assertIn("YA-", html)
        self.assertIn("Procesado", html)

        _, html = self.pedir("/alerts")
        self.assertIn("quedan 4 unidades", html)

        _, html = self.pedir("/reports")
        self.assertIn("251.64", html)

        _, html = self.pedir("/?q=TEC-006")
        self.assertIn("<dd>4</dd>", html)

        _, html = self.pedir("/orders", {"action": "Deshacer", "id": "1"})
        self.assertIn("Pendiente", html)

        _, html = self.pedir("/?q=TEC-006")
        self.assertIn("<dd>8</dd>", html)

    def test_permisos_por_rol(self):
        self.entrar("gerente")
        self.assertEqual(self.pedir("/settings")[0], 403)
        self.assertEqual(self.pedir("/reports")[0], 200)

        self.entrar("contador")
        self.assertEqual(self.pedir("/reports")[0], 200)
        self.assertEqual(self.pedir("/alerts")[0], 403)

        self.entrar("compras")
        self.assertEqual(self.pedir("/alerts")[0], 200)
        self.assertEqual(self.pedir("/settings")[0], 403)
        _, html = self.pedir(
            "/inventory", {"sku": "TEC-009", "stock": "6", "minimum": "5"}
        )
        self.assertIn("Inventario actualizado", html)

        self.entrar("ventas")
        self.assertEqual(self.pedir("/reports")[0], 403)
        self.assertEqual(self.pedir("/settings")[0], 403)

    def test_administrador_configura_estrategia(self):
        self.entrar("admin")
        estado, html = self.pedir("/settings")
        self.assertEqual(estado, 200)
        self.assertIn("Preferencias del sistema", html)

        _, html = self.pedir(
            "/settings",
            {
                "mode": "Descuento",
                "parameter": "10",
                "PayPal": "1",
                "Yape": "1",
            },
        )
        self.assertIn("Configuración guardada", html)

        _, html = self.pedir("/settings")
        self.assertIn('value="10"', html)

        _, html = self.pedir(
            "/orders", {"action": "Crear", "sku": "TEC-006", "qty": "1"}
        )
        self.assertIn("Pedido #1 actualizado", html)
        self.assertEqual(self.api.state.orders[0]["unit"], 6291)

    def test_sesion_requerida_y_cierre(self):
        estado, html = self.pedir("/")
        self.assertEqual(estado, 200)
        self.assertIn("Acceso al sistema", html)

        self.entrar("gerente")
        estado, html = self.pedir("/logout", {})
        self.assertEqual(estado, 200)
        self.assertIn("Acceso al sistema", html)

    def test_rechaza_origen_externo(self):
        self.entrar("gerente")
        estado, html = self.pedir(
            "/orders",
            {"action": "Crear", "sku": "TEC-006", "qty": "1"},
            cabeceras={"Origin": "http://sitio-externo.example"},
        )
        self.assertEqual(estado, 403)
        self.assertIn("Origen del formulario no autorizado", html)

    def test_muestra_aviso_si_la_api_no_responde(self):
        wsgi = make_server(
            "127.0.0.1",
            0,
            application("http://127.0.0.1:1"),
            handler_class=_HandlerSilencioso,
        )
        hilo = threading.Thread(target=wsgi.serve_forever, daemon=True)
        hilo.start()
        host, puerto = wsgi.server_address
        try:
            peticion = Request(
                f"http://{host}:{puerto}/login",
                data=urlencode(
                    {"user": "gerente", "password": "Demo2026!"}
                ).encode("utf-8"),
            )
            with self.assertRaises(HTTPError) as contexto:
                build_opener().open(peticion)
            self.assertEqual(contexto.exception.code, 503)
            html = contexto.exception.read().decode("utf-8")
            self.assertIn("API no disponible", html)
        finally:
            wsgi.shutdown()
            wsgi.server_close()
            hilo.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
