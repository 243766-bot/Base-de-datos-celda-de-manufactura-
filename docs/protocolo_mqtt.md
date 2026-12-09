# Protocolo MQTT

Broker sin usuario ni contraseña, solo para pruebas en red local. Puerto 1883.

## Flujo

```
HMI   --(asrs/solicitud)-->  WMS  --(asrs/cmd)-->  ESP32
ESP32 --(asrs/estado)----->  WMS y HMI
WMS   --(asrs/inventario)->  mapa de la HMI (mensaje retenido)
WMS   --(asrs/wms)-------->  HMI (resultado de la solicitud)
```

El WMS decide el casillero libre al ingresar una pieza y manda al ESP32 la orden ya resuelta.

## Topics

| Topic | De → a | Contenido |
|---|---|---|
| `asrs/solicitud` | HMI → WMS | Pide ingresar o extraer una pieza |
| `asrs/cmd` | WMS → ESP32 | Orden resuelta con casillero y coordenadas |
| `asrs/estado` | ESP32 → todos | `IDLE`, `MOVIENDO` o `ERROR` |
| `asrs/inventario` | WMS → HMI | Estado de cada casillero (retenido) |
| `asrs/wms` | WMS → HMI | Resultado de la solicitud, ok o error |
| `asrs/wms/status` | WMS → todos | `online` u `offline` (retenido) |

## Mensajes

Solicitud de la HMI:

```json
{"accion": "ingresar", "codigo": "PZA-1"}
{"accion": "extraer", "casillero": 3}
```

Orden al ESP32:

```json
{"accion": "ingresar", "casillero": 1, "coord": {"theta1": null, "theta2": null, "z": null}}
```

Inventario:

```json
{"1": "libre", "2": "ocupado", "3": "libre"}
```

Respuesta del WMS:

```json
{"ok": true, "accion": "ingresar", "casillero": 1}
{"ok": false, "error": "Estanteria llena"}
```

## Notas

- Si el ESP32 reporta `ERROR`, el WMS avisa en `asrs/wms` pero no deshace el movimiento en la base de datos. Hay que revisar el casillero físicamente.
- Las coordenadas (`theta1`, `theta2`, `z`) quedan en `null` hasta calibrar cada casillero.
- Si la IP del broker cambia, se actualiza con la variable `MQTT_HOST`.
