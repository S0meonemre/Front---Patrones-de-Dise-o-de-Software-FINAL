import argparse
import os
from html import escape
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit
from wsgiref.simple_server import make_server

from domain import GATEWAYS, PRICES
from service import ApiClient, ApiError, DEFAULT_API, Operations, Users

ROOT = Path(__file__).resolve().parent
CSS = (ROOT / "style.css").read_bytes()
NAV = {"/":"Catálogo","/orders":"Pedidos","/alerts":"Alertas",
       "/reports":"Reportes","/settings":"Configuración"}

def esc(value):
    return escape(str(value), quote=True)

def money(cents):
    return f"S/ {cents/100:,.2f}"

def form(action, fields, label):
    return f'<form method="post" action="{action}">{fields}<button>{label}</button></form>'

def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{esc(value)}">'

def number(name, label, value, low, high):
    return f'<label>{label}<input required type="number" name="{name}" value="{value}" min="{low}" max="{high}"></label>'

def select(name, label, choices, selected=None):
    options = "".join(f'<option{(" selected" if c == selected else "")}>{esc(c)}</option>' for c in choices)
    return f'<label>{label}<select required name="{name}">{options}</select></label>'

def table(headers, rows, stacked=False):
    head = "".join(f"<th scope='col'>{label}</th>" for label in headers)
    body = "".join(
        "<tr>"+"".join(f'<td data-label="{esc(label)}">{cell}</td>' for label,cell in zip(headers,row))+"</tr>"
        for row in rows
    )
    variant = " stacked" if stacked else ""
    return f'<div class="table{variant}"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'

NAV_ICONS = {"/":"▦","/orders":"≡","/alerts":"◷","/reports":"◫","/settings":"⚙"}
PAGE_COPY = {
    "Catálogo": "Consulta existencias, ajusta mínimos y crea pedidos.",
    "Pedidos": "Procesa ventas y consulta el historial de cada operación.",
    "Alertas": "Productos que cruzaron su mínimo de inventario.",
    "Reportes": "Consulta las ventas procesadas y sus referencias de pago.",
    "Configuración": "Administra las pasarelas y la política de precios.",
}
STATUS_TONES = {"Pendiente":"neutral","Procesando":"neutral","Procesado":"positive","Cancelado":"warning"}
ROLE_ROUTES = {"/alerts":{"Gerente","Compras"}, "/reports":{"Gerente","Contador"},
               "/settings":{"Administrador"}}

def layout(title, content, user, path, message=""):
    brand = '<a class="brand" href="/" aria-label="TechSolutions, inicio"><span class="brand-mark" aria-hidden="true">T</span><span>TechSolutions<small>Gestión comercial</small></span></a>'
    notice = f'<div class="notice" role="status">{esc(message)}</div>' if message else ""
    shell = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{title} | TechSolutions</title><link rel="stylesheet" href="/style.css"></head>"""
    if not user and path == "/login":
        return shell + f"""<body class="auth"><section class="auth-story">{brand}
        <div><span class="auth-tag">PLATAFORMA EMPRESARIAL</span>
        <h2>Tu operación, en un solo lugar.</h2>
        <p>Gestiona pedidos, inventario y reportes desde un mismo panel.</p></div>
        <small>Demostración académica</small></section>
        <main class="auth-main"><div class="auth-panel"><h1>{title}</h1>
        <p class="subtitle">Ingresa con un perfil de demostración.</p>{notice}{content}</div></main></body></html>"""
    if not user:
        return shell + f'<body><main class="standalone"><h1>{title}</h1>{notice}{content}</main></body></html>'
    nav = "".join(
        f'<a href="{url}" {("aria-current=page" if url == path else "")}>'
        f'<span class="nav-icon" aria-hidden="true">{NAV_ICONS[url]}</span>{label}</a>'
        for url,label in NAV.items() if url not in ROLE_ROUTES or user["role"] in ROLE_ROUTES[url]
    )
    role = esc(user["role"])
    account = esc(user["name"].capitalize())
    subtitle = f'<p class="subtitle">{PAGE_COPY[title]}</p>' if title in PAGE_COPY else ""
    return shell + f"""<body><a class="skip" href="#contenido">Saltar al contenido</a>
        <div class="workspace"><aside class="sidebar">{brand}
        <nav aria-label="Principal">{nav}</nav>
        <div class="sidebar-foot"><span class="demo-dot"></span> Entorno de demostración</div>
        </aside><div class="workspace-body"><header class="topbar">
        <span class="breadcrumb">Operaciones <span aria-hidden="true">/</span> {title}</span>
        <div class="account"><span class="avatar" aria-hidden="true">{account[0]}</span>
        <span class="account-name"><strong>{account}</strong><small>{role}</small></span>{form("/logout","","Salir")}</div>
        </header><main id="contenido" class="main"><div class="page-title"><h1>{title}</h1>{subtitle}</div>
        {notice}{content}</main></div></div></body></html>"""

def section(title, body, detail=""):
    caption = f'<p class="subtitle">{detail}</p>' if detail else ""
    return f'<section class="panel"><div class="panel-heading"><h2>{title}</h2>{caption}</div>{body}</section>'

def metric(label, value, tone=""):
    return f'<div class="metric {tone}"><span>{label}</span><strong>{value}</strong></div>'

def empty(title, detail):
    return f'<div class="empty"><strong>{title}</strong><p>{detail}</p></div>'

class Controller:
    def __init__(self, api, user):
        self.api, self.user = api, user
        self.ops = Operations(api)

    def require(self, *roles):
        if self.user["role"] not in roles:
            raise PermissionError("Tu perfil no tiene permiso para esta operación.")

    def catalog(self, query):
        term = query.get("q","").strip()
        data = self.api.catalogo(term, int(query.get("page","1")))
        can_sell = self.user["role"] in {"Administrador","Gerente","Ventas"}
        can_stock = self.user["role"] in {"Administrador","Gerente","Compras"}
        counts = data["stats"]
        metrics = '<div class="metrics">' + metric("Productos registrados",counts["productos"]) + \
                  metric("Unidades disponibles",counts["unidades"]) + metric("Bajo el mínimo",counts["bajo_minimo"],"metric-alert") + '</div>'
        cards = []
        for p in data["items"]:
            sku = hidden("sku",p["sku"])
            order = form("/orders", sku+hidden("action","Crear")+
                         number("qty","Cantidad",1,1,p["stock"]), "Crear pedido") if can_sell and p["stock"] else ""
            edit = form("/inventory",sku+number("stock","Stock",p["stock"],0,1000000)+
                        number("minimum","Mínimo",p["minimum"],0,1000000),"Guardar cambios") if can_stock else ""
            if edit:
                edit = f'<details><summary>Ajustar inventario</summary>{edit}</details>'
            low = p["stock_bajo"]
            badge = '<span class="pill warning">Stock bajo</span>' if low else '<span class="pill positive">Disponible</span>'
            cards.append(f'<article class="product"><div class="product-top"><span class="sku">{esc(p["sku"])}</span>{badge}</div>'
                         f'<h3>{esc(p["name"])}</h3><strong class="price">{money(p["price"])}</strong>'
                         f'<dl class="stock"><div><dt>Existencias</dt><dd>{p["stock"]}</dd></div>'
                         f'<div><dt>Mínimo</dt><dd>{p["minimum"]}</dd></div></dl>'
                         f'<div class="product-actions">{order}{edit}</div></article>')
        links = []
        for target, label in ((data["pagina"]-1,"← Anterior"),(data["pagina"]+1,"Siguiente →")):
            if 1 <= target <= data["paginas"]:
                links.append(f'<a class="button secondary" href="/?{esc(urlencode(dict(q=term,page=target)))}">{label}</a>')
        search = (f'<form class="search" role="search"><label>Buscar por nombre o código'
                  f'<input type="search" name="q" value="{esc(term)}" placeholder="Ej. teclado o TEC-008"></label>'
                  '<button>Buscar</button>' + ('<a class="button secondary" href="/">Limpiar</a>' if term else '') + '</form>')
        results = "".join(cards) or empty("Sin coincidencias","Prueba otro nombre o código de producto.")
        pager = f'<nav class="pager" aria-label="Paginación"><span>Página {data["pagina"]} de {data["paginas"]} · {data["total"]} productos</span><div>{" ".join(links)}</div></nav>'
        return metrics+section("Inventario de productos",search+f'<div class="grid">{results}</div>'+pager)

    def orders(self, query):
        role = self.user["role"]
        sell = role in {"Administrador","Gerente","Ventas"}
        gateways = [name for name in GATEWAYS if self.ops.config(name) == "1"]
        data = self.api.pedidos()
        rows = []
        for order in data["pedidos"]:
            def action(name, label, extra=""):
                return form("/orders",hidden("id",order["id"])+hidden("action",name)+extra,label)
            actions = ""
            if sell and order["status"] == "Pendiente":
                actions = action("Procesar","Procesar",select("gateway","Pasarela",gateways)) if gateways else "<p>Sin pasarelas habilitadas.</p>"
                actions += action("Descontar","Aplicar",number("percent","Descuento %",order["discount"],0,90))
                actions += action("Cancelar","Cancelar pedido")
            if sell and order["puede_deshacer"]:
                actions += action("Deshacer","Deshacer última acción")
            tone = STATUS_TONES.get(order["status"],"neutral")
            rows.append((order["id"],esc(order["name"]),order["qty"],money(order["total"]),f'<span class="pill {tone}">{esc(order["status"])}</span>',
                         esc(order["receipt"]) or "—",f'<div class="actions">{actions}</div>'))
        orders_table = table(("Pedido","Producto","Unidades","Total","Estado","Referencia","Acciones"),rows,stacked=True) if rows else empty(
            "Todavía no hay pedidos",'Crea tu primer pedido desde el <a href="/">catálogo</a>.')
        events = data["historial"]
        history_table = table(("Pedido","Acción","Fecha UTC"),
                              ((r["order_id"],esc(r["action"]),esc(r["at"])) for r in events)) if events else empty(
                                  "Sin movimientos","Aquí aparecerán las acciones registradas.")
        return section("Registro de pedidos",orders_table,"Los proveedores generan referencias de pago simuladas.")+section("Historial reciente",history_table)

    def alerts(self, query):
        self.require("Gerente","Compras")
        rows = self.api.notificaciones()["notificaciones"]
        content = '<ul class="alert-list">'+"".join(
            f'<li><span class="pill warning">Stock bajo</span><strong>{esc(r["mensaje"])}</strong></li>' for r in rows
        )+'</ul>' if rows else empty("Sin alertas","Aquí aparecerán los productos que crucen su mínimo de stock.")
        return section("Bandeja de inventario",content)

    def reports(self, query):
        self.require("Gerente","Contador")
        data = self.api.reportes()
        summary = '<div class="metrics two">'+metric("Total de ventas",money(data["total"]))+metric("Pedidos procesados",data["cantidad"])+'</div>'
        content = table(("Pedido","Producto","Unidades","Total","Referencia"),
                        ((o["id"],esc(o["sku"]),o["qty"],money(o["total"]),esc(o["receipt"])) for o in data["pedidos"])) if data["pedidos"] else empty(
                            "Sin ventas procesadas","Las ventas aparecerán al procesar un pedido.")
        return summary+section("Detalle de ventas",content)

    def settings(self, query):
        self.require("Administrador")
        configuracion = self.ops.configuracion()
        flags = "".join(f'<label class="gateway"><span><strong>{name}</strong><small>Pasarela simulada</small></span>'
                        f'<input type="checkbox" name="{name}" value="1" '
                        f'{("checked" if configuracion["pasarelas"].get(name) else "")} aria-label="Habilitar {name}"></label>' for name in GATEWAYS)
        gateways = f'<fieldset><legend>Pasarelas disponibles</legend><div class="gateway-grid">{flags}</div></fieldset>'
        modo = configuracion["precio"]["modo"]
        parametro = configuracion["precio"]["parametro"]
        mode = select("mode","Estrategia de precios",PRICES,modo)
        adjustment = number("parameter","Ajuste porcentual",parametro,-90,90)
        prices = ('<fieldset><legend>Política de precios</legend><div class="pricing-fields">'+mode+adjustment+'</div>'
                  '<p class="subtitle">En Descuento, usa un valor positivo. En Dinámico, usa un valor positivo para subir el precio o negativo para aplicar una tarifa de temporada.</p></fieldset>')
        return section("Preferencias del sistema",form("/settings",gateways+prices,"Guardar configuración"))

    def post(self,path,fields):
        if path == "/orders":
            self.require("Administrador","Gerente","Ventas")
            order = self.ops.execute(fields["action"],fields)
            return "/orders",f"Pedido #{order.id} actualizado."
        if path == "/inventory":
            self.require("Administrador","Gerente","Compras")
            self.ops.inventory(fields["sku"],int(fields["stock"]),int(fields["minimum"]))
            return "/","Inventario actualizado."
        if path == "/settings":
            self.require("Administrador")
            self.ops.configure(fields)
            return "/settings","Configuración guardada."
        raise ValueError("Operación desconocida.")

def login_content():
    fields = ('<label>Usuario<input required name="user" autocomplete="username"></label>'
              '<label>Contraseña<input required type="password" name="password" autocomplete="current-password"></label>')
    demo = ('<div class="demo-info"><strong>Perfiles disponibles</strong>'
            '<p>admin · gerente · contador · compras · ventas</p><p>Contraseña <code>Demo2026!</code></p></div>')
    return '<article class="login">'+form("/login",fields,"Iniciar sesión")+demo+'</article>'

def application(api_base):
    def app(env, respond):
        method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
        def send(status, body=b"", headers=()):
            respond(status,[("Content-Type","text/html; charset=utf-8"),("Content-Length",str(len(body))),
                            ("Cache-Control","no-store"),*headers])
            return [body]
        def redirect(url, cookie=None):
            headers = [("Location",url)]
            if cookie is not None:
                headers.append(("Set-Cookie",f"session={cookie}; Path=/; HttpOnly; SameSite=Strict"))
            return send("303 See Other",headers=headers)
        if path == "/style.css":
            respond("200 OK",[("Content-Type","text/css; charset=utf-8")])
            return [CSS]
        if path == "/health":
            # Health check del contenedor: no depende de la API ni de la sesión.
            return send("200 OK",b"ok",[("Content-Type","text/plain; charset=utf-8")])
        cookies = SimpleCookie(env.get("HTTP_COOKIE",""))
        token = cookies["session"].value if "session" in cookies else ""
        query = dict(parse_qsl(env.get("QUERY_STRING","")))
        api = ApiClient(api_base)
        users = Users(api)
        user = None

        def page(status, title, body, message=""):
            return send(status,layout(title,body,user,path,message).encode())

        try:
            user = users.current(token)
            controller = Controller(api.con_token(token) if token else api, user)
            if method == "POST":
                origin = env.get("HTTP_ORIGIN","")
                if origin and (urlsplit(origin).scheme != "http" or urlsplit(origin).netloc != env.get("HTTP_HOST")):
                    raise PermissionError("Origen del formulario no autorizado.")
                size = int(env.get("CONTENT_LENGTH") or 0)
                if not 0 <= size <= 16384:
                    raise ValueError("Formulario demasiado grande.")
                fields = dict(parse_qsl(env["wsgi.input"].read(size).decode(),keep_blank_values=True))
                if path == "/login":
                    return redirect("/",users.login(fields["user"].strip().lower(),fields["password"]))
                if path == "/logout":
                    users.logout(token)
                    return redirect("/login","; Max-Age=0")
                if not user:
                    return redirect("/login")
                target,message = controller.post(path,fields)
                return redirect(target+"?"+urlencode({"message":message}))
            if not user:
                if path != "/login":
                    return redirect("/login")
                return page("200 OK","Acceso al sistema",login_content())
            handlers = {"/":controller.catalog,"/orders":controller.orders,"/alerts":controller.alerts,
                        "/reports":controller.reports,"/settings":controller.settings}
            if path == "/login":
                return redirect("/")
            if path not in handlers:
                return page("404 Not Found","Página no encontrada",'<a href="/">Volver al catálogo</a>')
            return page("200 OK",NAV[path],handlers[path](query),query.get("message",""))
        except PermissionError as exc:
            if path == "/login" and not user:
                return page("403 Forbidden","Acceso al sistema",login_content(),str(exc))
            return page("403 Forbidden","Acceso denegado",'<a href="/login">Volver</a>',str(exc))
        except ApiError as exc:
            if exc.status in (401,403):
                if path == "/login" and not user:
                    return page("403 Forbidden","Acceso al sistema",login_content(),exc.mensaje)
                return page("403 Forbidden","Acceso denegado",'<a href="/login">Volver</a>',exc.mensaje)
            if exc.status == 503:
                return page("503 Service Unavailable","API no disponible",
                            '<p>Verifica que el backend REST esté en ejecución.</p><a href="/login">Volver</a>',exc.mensaje)
            target = "/orders" if path == "/orders" else "/settings" if path == "/settings" else "/"
            status = "400 Bad Request" if 400 <= exc.status < 500 else "502 Bad Gateway"
            return page(status,"Revisa la operación",f'<a href="{target}">Volver</a>',exc.mensaje)
        except (ValueError, KeyError) as exc:
            target = "/orders" if path == "/orders" else "/settings" if path == "/settings" else "/"
            message = str(exc) if isinstance(exc,ValueError) else "Falta un campo obligatorio."
            return page("400 Bad Request","Revisa la operación",f'<a href="{target}">Volver</a>',message)
    return app

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="TechSolutions, interfaz web")
    parser.add_argument(
        "--host",
        default=os.environ.get("HOST", "127.0.0.1"),
        help="Interfaz de escucha (por defecto: %(default)s). En Docker usa 0.0.0.0.",
    )
    parser.add_argument("--port",type=int,default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--api",default=DEFAULT_API,help="URL base de la API REST (por defecto: %(default)s)")
    options = parser.parse_args()
    with make_server(options.host,options.port,application(options.api)) as server:
        print(f"TechSolutions: http://{options.host}:{options.port} (API: {options.api})",flush=True)
        server.serve_forever()
