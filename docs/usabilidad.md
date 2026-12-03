# Informe de usabilidad

Evaluación por tareas con datos de demostración. La ejecución automatizada ejercita las rutas HTTP de la interfaz, el cliente REST y los patrones del backend. La observación con integrantes o usuarios queda pendiente y puede registrarse con el protocolo al final.

Las evidencias se obtienen con:

```powershell
python -m unittest discover -s "TechSolutions- front/tests" -v   # 16 pruebas
npm test --prefix "TechSolutions- backend"                         # 28 pruebas
```

| Tarea | Evidencia reproducible | Resultado |
| --- | --- | --- |
| Encontrar TEC-006 y recorrer el catálogo | `test_catalogo_busqueda_y_pagina_vacia` (frontend) e iterador del catálogo en `patterns.test.js` | El filtro identifica el SKU, la búsqueda vacía informa «Sin coincidencias» y la paginación entrega seis y tres productos. |
| Procesar una venta y localizar la alerta | `test_recorrido_de_pedido_desde_la_interfaz` (frontend) y `ciclo de un pedido` (backend) | El pedido pasa a Procesado, aparece el comprobante `YA-` y la alerta indica que quedan cuatro unidades. |
| Encontrar el total de la venta | `test_flujo_de_pedido_y_deshacer` y `test_recorrido_de_pedido_desde_la_interfaz` | Gerencia ve S/ 251.64 para cuatro unidades con 10 % de descuento. |
| Revertir un cobro de demostración | `test_flujo_de_pedido_y_deshacer` (frontend) y `deshace el procesamiento y restituye stock` (backend) | El estado vuelve a Pendiente, el stock se restituye y la venta sale del reporte. |
| Entender el rechazo de acceso | `test_permisos_por_rol` (frontend) y `control de acceso por rol` (backend) | La interfaz oculta rutas y la API rechaza con 403 los perfiles fuera del flujo autorizado. |
| Configurar la estrategia de precios | `test_administrador_configura_estrategia` (frontend) y `estrategia de precios` (backend) | Solo Administrador guarda la configuración; un pedido nuevo usa el precio cotizado (6291 céntimos). |

## Fricciones cubiertas por la interfaz

- Cuando el filtro deja el catálogo vacío, el mensaje indica que la búsqueda no tiene coincidencias.
- Cuando no hay pedidos, se ofrece un enlace directo al catálogo para iniciar el flujo.
- Cuando todas las pasarelas están deshabilitadas, el pedido pendiente muestra el motivo y permite otras acciones válidas.
- Si la API no responde, la interfaz muestra una página 503 «API no disponible» con la indicación de revisar el backend.
- Los formularios numeran cantidades, mínimo y descuento mediante etiquetas y rangos. Las confirmaciones se anuncian como mensajes de estado.
- Los importes se muestran siempre en soles con dos decimales a partir de céntimos enteros.

Estas decisiones surgieron durante la revisión de los flujos y deben contrastarse con participantes.

## Revisión de escritorio y móvil

Se navegó en Chromium con áreas de 1440 × 1000 y 390 × 844. En móvil se inició sesión, se buscó TEC-006, se creó un pedido de cuatro unidades, se procesó con Yape, se consultaron la alerta y el reporte, y se deshizo el procesamiento. El recorrido utilizó las respuestas WSGI de la aplicación contra la API de demostración.

| Hallazgo en la revisión de interfaz | Cambio aplicado | Verificación |
| --- | --- | --- |
| La tabla de pedidos podía dejar sus acciones fuera de la vista móvil. | En pantallas pequeñas, cada pedido muestra sus campos y acciones como ficha. | A 390 px se procesó y revirtió un pedido sin desplazamiento horizontal en el registro. |
| El stock y el mínimo se leían dentro de una sola frase. | Se muestran dos valores etiquetados y un indicador de stock bajo. | El catálogo se revisó en las vistas móvil y escritorio. |
| Los errores de la API llegaban como texto genérico. | El cliente REST extrae `error.mensaje` y la interfaz muestra el motivo real. | Se probó una pasarela deshabilitada y un stock insuficiente. |

## Protocolo con participantes

1. Probar con una base recién inicializada. Asignar a cada participante un perfil del caso y dar solo el objetivo, sin indicar el camino.
2. Pedir que encuentre un SKU, cambie el mínimo, cree y procese una venta, localice la alerta y revierta la operación. Hacer solo las tareas permitidas por su rol.
3. Registrar por tarea éxito autónomo, tiempo, desvíos, mensajes observados y comentario textual autorizado.
4. Priorizar bloqueos y errores repetidos. Registrar el cambio aplicado y el resultado de repetir la tarea.

Registro por completar por el equipo: participante anónimo, perfil, tarea, resultado, tiempo, problema, cambio y verificación.
