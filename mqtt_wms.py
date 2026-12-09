"""
WMS del ASRS conectado a MQTT.

Flujo (el registro en la base de datos se hace cuando el robot TERMINA):
  HMI   --(asrs/cmd)-->  ESP32      orden con el casillero ya elegido por la HMI
  WMS escucha asrs/cmd y guarda la orden pendiente
  ESP32 --(asrs/estado)-->  MOVIENDO ... IDLE
  Al llegar IDLE (despues de MOVIENDO) el WMS aplica la orden en MySQL:
      ingresar -> casillero ocupado, con hora de entrada
      extraer  -> casillero libre
  Si llega ERROR, la orden pendiente se descarta y la base de datos no cambia.
  WMS --(asrs/inventario, retenido)-->  mapa de la HMI   {"1":"libre","2":"ocupado",...}
  WMS --(asrs/inventario/detalle, retenido)-->  lo mismo con la hora de entrada
  WMS --(asrs/wms)-->  resultado de cada orden aplicada (ok o error)
  WMS --(asrs/wms/status, retenido)-->  {"wms":"online"} u {"wms":"offline"}

Uso:   python mqtt_wms.py
Antes: pip install -r requirements.txt  (y tener MySQL encendido)

Variables de entorno (valor por defecto entre parentesis):
  MQTT_HOST (192.168.0.18)   MQTT_PORT (1883)
  WMS_DB_HOST, WMS_DB_USER, WMS_DB_PASSWORD, WMS_DB_NAME, WMS_NUM_CASILLEROS (ver wms.py)
"""
import json
import os
import time
from datetime import datetime

import paho.mqtt.client as mqtt

import wms

HOST = os.getenv("MQTT_HOST", "192.168.0.18")
PORT = int(os.getenv("MQTT_PORT", "1883"))

T_CMD = "asrs/cmd"                      # HMI -> ESP32 (el WMS solo escucha)
T_ESTADO = "asrs/estado"                # ESP32 -> todos (IDLE, MOVIENDO, ERROR)
T_INVENTARIO = "asrs/inventario"        # WMS -> mapa de la HMI (retenido)
T_DETALLE = "asrs/inventario/detalle"   # WMS -> inventario con hora de entrada (retenido)
T_RESPUESTA = "asrs/wms"                # WMS -> HMI (resultado de cada orden)
T_STATUS = "asrs/wms/status"            # WMS en linea o desconectado (retenido)

ORDEN_VENCE_S = 180   # una orden pendiente que no termina en este tiempo se descarta

con = None
pendiente = None      # {"orden": {...}, "t": segundos, "vio_moviendo": bool}


def log(*args):
    print(datetime.now().strftime("%H:%M:%S"), *args, flush=True)


def publicar(client, topic, data, retain=False):
    texto = json.dumps(data, ensure_ascii=False)
    client.publish(topic, texto, qos=1, retain=retain)
    log("->", topic, texto)


def publicar_inventario(client):
    """Publica todos los casilleros cada vez, no solo el que cambio (mensajes retenidos)."""
    casilleros = wms.estado_estanteria(con)
    mapa = {str(c["id"]): ("libre" if c["estado"] == "LIBRE" else "ocupado") for c in casilleros}
    detalle = {}
    for c in casilleros:
        if c["estado"] == "LIBRE":
            detalle[str(c["id"])] = {"estado": "libre"}
        else:
            detalle[str(c["id"])] = {"estado": "ocupado", "hora": c["hora_entrada"]}
    publicar(client, T_INVENTARIO, mapa, retain=True)
    publicar(client, T_DETALLE, detalle, retain=True)


def leer_estado(payload):
    """El ESP32 puede mandar texto plano (IDLE) o JSON ({"estado":"IDLE"})."""
    valor = payload.strip()
    try:
        dato = json.loads(payload)
        if isinstance(dato, dict):
            valor = str(dato.get("estado", valor))
        elif isinstance(dato, str):
            valor = dato
    except ValueError:
        pass
    return valor.strip().upper()


def manejar_cmd(client, payload):
    """Guarda la orden de la HMI; todavia no cambia la base de datos."""
    global pendiente
    try:
        msg = json.loads(payload)
        accion = msg.get("accion")
        casillero = int(msg["casillero"])
    except (ValueError, KeyError, TypeError, AttributeError):
        log("asrs/cmd ignorado (no es una orden de ingresar/extraer con casillero)")
        return
    if accion not in ("ingresar", "extraer"):
        log("asrs/cmd ignorado (accion desconocida)")
        return
    if pendiente is not None:
        log("Aviso: llego una orden nueva y la anterior no habia terminado; se reemplaza")
    pendiente = {
        "orden": {"accion": accion, "casillero": casillero, "codigo": msg.get("codigo")},
        "t": time.time(),
        "vio_moviendo": False,
    }
    log(f"Orden pendiente: {accion} casillero {casillero}")


def aplicar_orden(client):
    """El robot termino: ahora si se actualiza MySQL y se publica el inventario."""
    global pendiente
    orden = pendiente["orden"]
    pendiente = None
    con.ping(reconnect=True, attempts=3, delay=1)
    if orden["accion"] == "ingresar":
        res = wms.registrar_ingreso(con, orden["casillero"], orden.get("codigo"))
    else:
        res = wms.extraer_pieza(con, orden["casillero"])
    if res["ok"]:
        publicar(client, T_RESPUESTA, {"ok": True, "accion": orden["accion"], "casillero": orden["casillero"]})
    else:
        publicar(client, T_RESPUESTA, {
            "ok": False,
            "error": res["error"] + ". El robot ya se movio: revisar el casillero fisicamente.",
        })
    publicar_inventario(client)


def manejar_estado(client, payload):
    global pendiente
    estado = leer_estado(payload)
    log("robot:", estado)

    if "ERROR" in estado:
        if pendiente is not None:
            log("ERROR del robot: se descarta la orden pendiente y la base de datos no cambia")
            pendiente = None
        publicar(client, T_RESPUESTA, {
            "ok": False,
            "error": "El robot reporto ERROR. No se cambio el inventario; revisar fisicamente el casillero.",
        })
        return

    if pendiente is None:
        return
    if estado == "MOVIENDO":
        pendiente["vio_moviendo"] = True
    elif estado == "IDLE":
        if time.time() - pendiente["t"] > ORDEN_VENCE_S:
            log("La orden pendiente vencio; se descarta")
            pendiente = None
        elif pendiente["vio_moviendo"]:
            aplicar_orden(client)
        # IDLE sin haber visto MOVIENDO: el robot aun no empieza, se sigue esperando


def on_connect(client, userdata, flags, rc, *extra):
    if getattr(rc, "is_failure", rc != 0):
        log("No se pudo conectar al broker:", rc)
        return
    log(f"Conectado al broker {HOST}:{PORT}")
    client.subscribe([(T_CMD, 1), (T_ESTADO, 1)])
    publicar(client, T_STATUS, {"wms": "online"}, retain=True)
    publicar_inventario(client)


def on_disconnect(client, userdata, *args):
    log("Desconectado del broker; se reintentara solo")


def on_message(client, userdata, msg):
    payload = msg.payload.decode("utf-8", errors="replace")
    log("<-", msg.topic, payload)
    try:
        if msg.topic == T_CMD:
            manejar_cmd(client, payload)
        elif msg.topic == T_ESTADO:
            manejar_estado(client, payload)
    except Exception as e:  # que un error no tumbe el programa
        log("ERROR procesando el mensaje:", repr(e))
        publicar(client, T_RESPUESTA, {"ok": False, "error": f"Error interno del WMS: {e}"})


def crear_cliente():
    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="wms-asrs")
    except AttributeError:  # paho-mqtt 1.x
        c = mqtt.Client(client_id="wms-asrs")
    return c


def main():
    global con
    wms.crear_base_de_datos()
    con = wms.conectar()
    log("Base de datos lista")

    client = crear_cliente()
    client.will_set(T_STATUS, json.dumps({"wms": "offline"}), qos=1, retain=True)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=10)
    client.connect_async(HOST, PORT, keepalive=30)
    try:
        client.loop_forever(retry_first_connection=True)
    except KeyboardInterrupt:
        publicar(client, T_STATUS, {"wms": "offline"}, retain=True)
        client.disconnect()
        log("WMS detenido")


if __name__ == "__main__":
    main()
