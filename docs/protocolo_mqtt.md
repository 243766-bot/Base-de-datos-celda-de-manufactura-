# Protocolo MQTT

Broker sin usuario ni contraseña, solo para pruebas en red local. Puerto 1883.

## Flujo

```
HMI   --(asrs/cmd)------->  ESP32   (la HMI elige el casillero y manda la orden)
WMS escucha asrs/cmd y guarda la orden pendiente
ESP32 --(asrs/estado)---->  MOVIENDO ... IDLE   (o ERROR)
WMS   aplica la orden en MySQL cuando llega IDLE (después de MOVIENDO)
WMS   --(asrs/inventario)->  mapa de la HMI (retenido)
```

El inventario solo cambia cuando el robot termina. Si el robot reporta `ERROR`, la orden pendiente se descarta y la base de datos no cambia.

## Topics

| Topic | De → a | Contenido |
|---|---|---|
| `asrs/cmd` | HMI → ESP32 (el WMS escucha) | Orden con el casillero ya elegido |
| `asrs/estado` | ESP32 → todos | `{"estado":"IDLE"}`, `{"estado":"MOVIENDO"}` o `{"estado":"ERROR"}` |
| `asrs/inventario` | WMS → HMI | Estado de todos los casilleros (retenido) |
| `asrs/inventario/detalle` | WMS → HMI | Lo mismo, con la hora de entrada (retenido) |
| `asrs/wms` | WMS → HMI | Resultado de cada orden aplicada, ok o error |
| `asrs/wms/status` | WMS → todos | `{"wms":"online"}` u `{"wms":"offline"}` (retenido) |

## Mensajes

Orden de la HMI (el campo `codigo` es opcional):

```json
{"accion": "ingresar", "casillero": 1, "codigo": "PZA-1"}
{"accion": "extraer", "casillero": 3}
```

Inventario (siempre todos los casilleros, en minúsculas):

```json
{"1": "libre", "2": "ocupado", "3": "libre"}
```

Inventario con detalle:

```json
{"2": {"estado": "ocupado", "hora": "2026-12-08T20:47:01"}, "3": {"estado": "libre"}}
```

Respuesta del WMS:

```json
{"ok": true, "accion": "ingresar", "casillero": 1}
{"ok": false, "error": "El casillero 1 esta LIBRE. El robot ya se movio: revisar el casillero fisicamente."}
```

## Notas

- El WMS publica el inventario al arrancar y cada vez que cambia algo.
- Una orden pendiente que no termina en 180 segundos se descarta.
- Si el WMS recibe una orden que no coincide con la base de datos (por ejemplo, ingresar a un casillero ocupado), avisa en `asrs/wms` y publica el inventario real.
- El número de casilleros se configura con la variable `WMS_NUM_CASILLEROS` (por defecto 10).
- Si la IP del broker cambia, se actualiza con la variable `MQTT_HOST`.
