"""Etiquetas de presentación compartidas con la API REST.

La lógica de dominio (Adapter, Proxy, Observer, Command, Memento, Strategy e
Iterator) vive ahora en el backend Node.js. El frontend solo presenta datos y
delega las operaciones a la API.
"""

GATEWAYS = ("PayPal", "Yape", "Plin")
PRICES = ("Estándar", "Descuento", "Dinámico")
