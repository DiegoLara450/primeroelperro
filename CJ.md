# Integración con CJ Dropshipping

Esta guía describe la automatización de operaciones: crear pedidos al proveedor, resolver variantes, sincronizar inventario y traer rastreo a la tienda.

La integración está **desactivada por defecto**. Si no hay `CJ_API_KEY` ni `CJ_ACCESS_TOKEN`, no se abre ninguna conexión: el checkout manual, Stripe y el admin siguen funcionando exactamente igual.

## 1. Configuración

Copia `.env.example` a `.env` y completa:

```env
CJ_API_KEY=CJUserNum@api:tu-key
CJ_ACCESS_TOKEN=
CJ_API_BASE=https://developers.cjdropshipping.com
CJ_PAY_TYPE=3
CJ_LOGISTIC_NAME=CJPacket Ordinary
CJ_FROM_COUNTRY=CN
CJ_DESTINATION_COUNTRY=MX
CJ_STOCK_COUNTRY=MX
CJ_SANDBOX=1
CJ_TIMEOUT=20
```

- `CJ_API_KEY`: key de **My CJ > API**. La librería la canjea por un `accessToken` y lo guarda en memoria hasta cerca de su expiración.
- `CJ_ACCESS_TOKEN`: alternativa para inyectar un token ya emitido. Si está presente, se usa directamente.
- `CJ_PAY_TYPE`:
  - `3` (recomendado al empezar): crear el pedido en CJ **sin pagarlo** con saldo CJ.
  - `2`: crear y pagar de una vez con saldo CJ. Requiere saldo suficiente.
  - No usar `1`: `cjPayUrl` está deprecado.
- `CJ_SANDBOX=1`: marca los pedidos como sandbox mientras validas el formato real de respuestas.
- `CJ_STOCK_COUNTRY`: filtra inventario por país. Vacío suma todos los almacenes devueltos.

## 2. Flujo de un pedido

1. El cliente paga con Stripe o el admin marca el pedido como **Confirmed**.
2. `shop/cj.py::submit_for_order()` llama a `create_order()`.
3. `create_order()`:
   - Busca la variante real con `GET /api2.0/v1/product/query?productSku=...` y guarda `vid`, `variantSku` e inventario en el producto.
   - Envía `POST /api2.0/v1/shopping/order/createOrderV2` con `payType=3` por defecto.
   - Guarda en `SupplierOrder` el payload exacto, la respuesta, `cj_order_id`, costo USD y estado.
4. Si CJ falla, el pedido del cliente **no se rompe**: se registra el error en `error_message` y se puede reintentar desde el admin.

Payload simplificado:

```json
{
  "orderNumber": "PEP-8",
  "shippingCountryCode": "MX",
  "shippingCountry": "Mexico",
  "shippingProvince": "CDMX",
  "shippingCity": "CDMX",
  "shippingCustomerName": "Ana Pérez",
  "shippingAddress": "Calle 1",
  "shippingZip": "06000",
  "payType": 3,
  "logisticName": "CJPacket Ordinary",
  "fromCountryCode": "CN",
  "orderFlow": 1,
  "isSandbox": 1,
  "shopAmount": "12.61",
  "products": [
    {
      "vid": "...",
      "sku": "CJGY1809057-Rojo",
      "quantity": 1,
      "unitPrice": "12.61",
      "storeLineItemId": "42"
    }
  ]
}
```

`shopAmount` y `unitPrice` van en **USD**, moneda en la que se guardan los precios y costos en la base de datos.

### Idempotencia

`SupplierOrder` tiene un `OneToOneField` a `Order`. Si ya existe un registro con `cj_order_id`, `create_order()` lo devuelve sin llamar a CJ otra vez. Un reintento después de un error actualiza el payload antes de volver a enviarlo.

## 3. Inventario

`cj_sync_products()` recorre los productos con SKU de CJ y llama a:

- `GET /api2.0/v1/product/query?productSku=...`
- si hace falta, `GET /api2.0/v1/product/query?variantSku=...`

De `variants[].inventories[].totalInventory` obtiene `stock`. Cuando el stock es `0`:

- `available=False`
- `disabled_by_stock=True`

Cuando vuelve a haber existencia, se reactiva automáticamente. `stock_checked_at` deja constancia de la última consulta.

Comando:

```bash
python manage.py cj_sync --products
python manage.py cj_sync --products --product-id 26
```

También está la acción de admin **Sync stock from CJ** en la lista de productos.

## 4. Rastreo

`cj_sync_tracking()` consulta los pedidos `SUBMITTED` o `SHIPPED` y llama a:

- `GET /api2.0/v1/shopping/order/getOrderDetail?orderId=...`
- `GET /api2.0/v1/logistic/trackInfo?trackNumber=...`

Guardamos:

- `trackNumber` → `tracking_number`
- `trackingUrl` → `tracking_url`
- `trackingStatus` → `tracking_status`
- `logisticName` / `lastMileCarrier` → `logistic_name`
- `orderStatus` → `cj_status` y `SupplierOrder.status`

Cuando aparece un número de rastreo:

- El pedido pasa a `SHIPPED`.
- Se otorgan los puntos de lealtad (solo una vez, vía `rewards.award_for_order()`).
- Se envía el correo de estado con número de rastreo, transportista, estado y enlace. `notified_shipped` evita duplicados.

Comando:

```bash
python manage.py cj_sync --orders --limit 50
python manage.py cj_sync   # inventario + rastreo
```

También está la acción **Sync tracking from CJ** en `Shop > Supplier orders`.

## 5. Admin

- `Shop > Orders`: acción **Send to CJ** y bloque de solo lectura **Supplier (CJ)** con ID y rastreo.
- `Shop > Supplier orders`: payloads de request/response para auditoría.
- `Shop > Products`: columnas `stock` y acción de sincronización.

Programa `cj_sync` con cron cada 15–30 minutos en producción. Es seguro ejecutarlo varias veces.

## 6. Pruebas y validación en vivo

Las pruebas usan mocks y no requieren credenciales:

```bash
python manage.py test shop
```

Cubren: integración desactivada, creación idempotente con `payType=3`, resolución de variante, sincronización de tracking con correo único y activación/desactivación por stock.

Antes de usar credenciales reales:

1. Configura `CJ_SANDBOX=1`.
2. Ejecuta `python manage.py cj_send_order <id> --sandbox`.
3. Revisa `request_payload` y `response_payload` en el admin.
4. Ejecuta `cj_sync --orders` y comprueba que `orderStatus`, `trackNumber` y `trackingUrl` lleguen con los nombres esperados.
5. Solo cuando los campos coincidan, cambia `CJ_SANDBOX=0` y, si quieres cobrar automáticamente en CJ, `CJ_PAY_TYPE=2`.

Si CJ cambia el formato de una respuesta, el error queda registrado en `error_message` y en los logs; no afecta al checkout ni a los correos ya enviados.

## 7. Endpoints usados

| Operación | Endpoint |
| --- | --- |
| Token | `POST /api2.0/v1/authentication/getAccessToken` |
| Producto/variantes | `GET /api2.0/v1/product/query` |
| Crear pedido | `POST /api2.0/v1/shopping/order/createOrderV2` |
| Detalle de pedido | `GET /api2.0/v1/shopping/order/getOrderDetail` |
| Tracking | `GET /api2.0/v1/logistic/trackInfo` |

Documentación oficial: <https://developers.cjdropshipping.com/en/api/api2/>.
