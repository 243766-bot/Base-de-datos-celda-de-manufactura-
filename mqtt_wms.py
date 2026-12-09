"""
WMS del ASRS conectado a MQTT.

Flujo:
  HMI  --(asrs/solicitud)-->  WMS  --(asrs/cmd)-->  ESP32
  ESP32 --(asrs/estado)-->  WMS (y HMI)
  WMS  --(asrs/inventario, retenido)-->  mapa de la HMI
  WMS  --(asrs/wms)-->  respuesta de la solicitud (ok / error) para la HMI

El WMS decide el casillero libre al ingresar una pieza, actualiza la base de
datos y manda al ESP32 la orden ya resuelta (con casillero y coordenadas).

Uso:   python mqtt_wms.py
Antes: pip install -r requirements.txt  (y tener MySQL encendido)

Configuracion por variables de entorno (valores por defecto entre parentesis):
  MQTT_HOST (192.168.0.18)   MQTT_PORT (1883)
  WMS_DB_HOST, WMS_DB_USER, WMS_DB_PASSWORD, WMS_DB_NAME   (ver wms.py)
"""
import json
import os
import time
from datetime import datetime

import paho.mqtt.client as mqtt

import wms

HOST = os.getenv("MQTT_HOST", "192.168.0.18")
PORT = int(os.getenv("MQTT_PORT", "1883"))

T_SOLICITUD = "asrs/solicitud"        # HMI -> WMS   (ingresar / extraer)
T_CMD = "asrs/cmd"                    # WMS -> ESP32 (orden ya resuelta)
T_ESTADO = "asrs/estado"              # ESP32 -> todos (IDLE, MOVIENDO, ERROR)
T_INVENTARIO = "asrs/inventario"      # WMS -> mapa de la HMI (retenido)
T_RESPUESTA = "asrs/wms"              # WMS -> HMI (ok / error de la solicitud)
T_STATUS = "asrs/wms/status"          # WMS en linea o desconectado (retenido)

MAX_MOVIENDO_S = 60   # si el robot dice MOVIENDO mas tiempo que esto, se considera un aviso viejo

con = None
estado_robot = {"valor": "IDLE", "desde": time.time()}


def log(*args):
    print(datetime.now().strftime("%H:%M:%S"), *args, flush=True)


def publicar(client, topic, data, retain=False):
    texto = json.dumps(data, ensure_ascii=False)
    client.publish(topic, texto, qos=1, retain=retain)
    log("->", topic, texto)


def publicar_inventario(client):
    """Publica {"1":"libre","2":"ocupado",...}; retenido para que el mapa lo reciba al conectarse."""
    mapa = {str(c["id"]): c["estado"].lower() for c in wms.estado_estanteria(con)}
    publicar(client, T_INVENTARIO, mapa, retain=True)


def robot_ocupado():
    if estado_robot["valor"] != "MOVIENDO":
        return False
    return (time.time() - estado_robot["desde"]) < MAX_MOVIENDO_S


def manejar_solicitud(client, payload):
    # Reconecta a MySQL si la conexion se cerro por inactividad
    con.ping(reconnect=True, attempts=3, delay=1)

    if robot_ocupado():
        publicar(client, T_RESPUESTA, {"ok": False, "error": "El robot esta en movimiento, intenta de nuevo"})
        return

    res = wms.procesar_comando(con, payload)
    if not res["ok"]:
        publicar(client, T_RESPUESTA, {"ok": False, "error": res["error"]})
        return

    orden = {
        "accion": "ingresar" if res["accion"] == "guardar" else "extraer",
        "casillero": res["casillero"],
        "coord": res["coord"],
    }
    publicar(client, T_CMD, orden)
    publicar(client, T_RESPUESTA, {"ok": True, "accion": orden["accion"], "casillero": res["casillero"]})
    publicar_inventario(client)


def manejar_estado(client, payload):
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
    valor = valor.strip().upper()
    estado_robot["valor"], estado_robot["desde"] = valor, time.time()
    log("robot:", valor)
    if "ERROR" in valor:
        publicar(client, T_RESPUESTA, {
            "ok": False,
            "error": "El robot reporto ERROR. Revisar fisicamente el casillero y corregir el inventario si hace falta.",
        })


def on_connect(client, userdata, flags, rc, *extra):
    if getattr(rc, "is_failure", rc != 0):
        log("No se pudo conectar al broker:", rc)
        return
    log(f"Conectado al broker {HOST}:{PORT}")
    client.subscribe([(T_SOLICITUD, 1), (T_ESTADO, 1)])
    publicar(client, T_STATUS, {"wms": "online"}, retain=True)
    publicar_inventario(client)


def on_disconnect(client, userdata, *args):
    log("Desconectado del broker; se reintentara solo")


def on_message(client, userdata, msg):
    payload = msg.payload.decode("utf-8", errors="replace")
    log("<-", msg.topic, payload)
    try:
        if msg.topic == T_SOLICITUD:
            manejar_solicitud(client, payload)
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
