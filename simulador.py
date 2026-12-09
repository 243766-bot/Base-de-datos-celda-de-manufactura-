"""
Simulador de la HMI y del ESP32 para probar el WMS sin hardware.

1) En una terminal:  python mqtt_wms.py
2) En otra:          python simulador.py

Hace el papel de la HMI (elige el primer casillero libre y publica la orden en
asrs/cmd) y del ESP32 (contesta MOVIENDO y luego IDLE, o ERROR en una prueba).
Imprime todo lo que pasa en los temas asrs/#.

Variables: MQTT_HOST (192.168.0.18), MQTT_PORT (1883)
"""
import json
import os
import threading
import time

import paho.mqtt.client as mqtt

HOST = os.getenv("MQTT_HOST", "192.168.0.18")
PORT = int(os.getenv("MQTT_PORT", "1883"))

inventario = {}                 # lo ultimo que publico el WMS en asrs/inventario
robot_falla = {"siguiente": False}


def crear_cliente():
    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="simulador-asrs")
    except AttributeError:
        return mqtt.Client(client_id="simulador-asrs")


def primer_libre():
    for k in sorted(inventario, key=int):
        if inventario[k] == "libre":
            return int(k)
    return None


def main():
    client = crear_cliente()
    listo = threading.Event()

    def on_connect(c, u, flags, rc, *extra):
        c.subscribe("asrs/#", qos=1)
        listo.set()

    def robot_responde():                      # papel del ESP32
        client.publish("asrs/estado", json.dumps({"estado": "MOVIENDO"}), qos=1)
        time.sleep(1.0)
        if robot_falla["siguiente"]:
            robot_falla["siguiente"] = False
            client.publish("asrs/estado", json.dumps({"estado": "ERROR"}), qos=1)
        else:
            client.publish("asrs/estado", json.dumps({"estado": "IDLE"}), qos=1)

    def on_message(c, u, msg):
        texto = msg.payload.decode("utf-8", errors="replace")
        print(f"   [{msg.topic}] {texto}" + ("  (retenido)" if msg.retain else ""))
        if msg.topic == "asrs/inventario":
            inventario.clear()
            inventario.update(json.loads(texto))
        if msg.topic == "asrs/cmd":
            threading.Thread(target=robot_responde, daemon=True).start()

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(HOST, PORT, keepalive=30)
    client.loop_start()
    listo.wait(5)
    time.sleep(1)

    def hmi(accion, casillero=None, codigo=None):
        orden = {"accion": accion, "casillero": casillero}
        if codigo:
            orden["codigo"] = codigo
        client.publish("asrs/cmd", json.dumps(orden), qos=1)

    pasos = [
        ("HMI: ingresar (primer casillero libre)", lambda: hmi("ingresar", primer_libre(), "PRUEBA-1")),
        ("HMI: ingresar otra pieza",               lambda: hmi("ingresar", primer_libre(), "PRUEBA-2")),
        ("HMI: extraer el casillero 1",            lambda: hmi("extraer", 1)),
        ("HMI: extraer de nuevo el 1 (ya esta libre; el WMS avisa del error)", lambda: hmi("extraer", 1)),
        ("HMI: ingresar, pero el robot reporta ERROR (no debe cambiar nada)",
         lambda: (robot_falla.update(siguiente=True), hmi("ingresar", primer_libre(), "PRUEBA-3"))),
    ]
    for i, (titulo, accion) in enumerate(pasos, 1):
        print(f"\n{i}) {titulo}")
        accion()
        time.sleep(4)   # da tiempo a que el robot simulado termine

    print("\nFin de la prueba")
    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
