# WMS del módulo ASRS

Sistema de gestión de almacén (WMS) del módulo de transporte y almacenamiento de piezas automatizado para la celda de manufactura flexible de la Universidad Politécnica de Chiapas. Proyecto de estadía TSU.

Este repositorio contiene la parte de **base de datos e inventario** del módulo: decide en qué casillero se guarda cada pieza, registra los movimientos en MySQL y se comunica con la HMI y el ESP32 por MQTT.

## Qué hace

- Maneja 10 casilleros de la estantería en arco, cada uno con estado (`LIBRE`, `OCUPADO`, `RESERVADO`, `FALLA`), pieza, hora de entrada y coordenadas del brazo SCARA (theta1, theta2, z).
- La HMI elige el casillero y publica la orden en `asrs/cmd`; el WMS la guarda como pendiente.
- **Cuando el robot termina** (`IDLE` después de `MOVIENDO`), el WMS aplica la orden: ingresar marca el casillero como ocupado con su hora de entrada, y extraer lo libera. Si el robot reporta `ERROR`, no cambia nada.
- Cada operación es una transacción con bloqueo de filas (`SELECT ... FOR UPDATE`), para no asignar dos veces el mismo casillero.
- Guarda el historial de entradas y salidas en la tabla `movimientos`.
- Publica el mapa de casilleros (retenido) para que la HMI lo muestre.

## Estructura

| Archivo | Descripción |
|---|---|
| `schema.sql` | Base de datos `wms_asrs`: tablas `piezas`, `casilleros` y `movimientos` |
| `wms.py` | Lógica de inventario (ingresar, extraer, estado de la estantería) |
| `mqtt_wms.py` | Programa que conecta el WMS al broker MQTT |
| `simulador.py` | Simula la HMI y el ESP32 para probar sin hardware |
| `docs/protocolo_mqtt.md` | Topics y formato de los mensajes |

## Requisitos

- Python 3.10 o superior
- MySQL 8 o MariaDB
- Un broker MQTT (Mosquitto)

```
pip install -r requirements.txt
```

## Configuración

Los datos de conexión se leen de variables de entorno. En Windows (cmd):

```
set "WMS_DB_PASSWORD=tu_contraseña"
set MQTT_HOST=192.168.0.18
```

| Variable | Valor por defecto |
|---|---|
| `WMS_DB_HOST` | `localhost` |
| `WMS_DB_USER` | `root` |
| `WMS_DB_PASSWORD` | vacío |
| `WMS_DB_NAME` | `wms_asrs` |
| `WMS_NUM_CASILLEROS` | `10` |
| `MQTT_HOST` | `192.168.0.18` |
| `MQTT_PORT` | `1883` |

## Uso

1. Enciende MySQL y el broker Mosquitto.
2. Ejecuta el WMS (crea la base de datos si no existe):

   ```
   python mqtt_wms.py
   ```
3. Para probar sin hardware, en otra terminal:

   ```
   python simulador.py
   ```

También se puede probar solo la lógica de inventario, sin MQTT:

```
python wms.py
```

## Estado del proyecto

- Base de datos, lógica de inventario y puente MQTT: funcionando.
- Integración con la HMI: probada.
- Pendiente: calibración de las coordenadas de cada casillero, prueba completa con el ESP32 y confirmar si son 9 o 10 casilleros.

## Equipo

- Víctor Alfonso Álvarez Castillo: base de datos y lógica del WMS
- Leonardo Ventura: HMI y MQTT
- Emanuel: control, electrónica y firmware del ESP32
- Gera: diseño mecánico y CAD
