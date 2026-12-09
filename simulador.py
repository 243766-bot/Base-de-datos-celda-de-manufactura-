"""
Simulador de la HMI y del ESP32 para probar el WMS sin hardware.

1) En una terminal:  python mqtt_wms.py
2) En otra:          python simulador.py

Hace el papel de la HMI (manda solicitudes a asrs/solicitud) y del ESP32
(contesta MOVIENDO y luego IDLE a cada orden de asrs/cmd), e imprime todo
lo que pasa en los temas asrs/#.

Variables: MQTT_HOST (192.168.0.18), MQTT_PORT (1883)
"""
import json
import os
import threading
import time

import paho.mqtt.client as mqtt

HOST = os.getenv("MQTT_HOST", "192.168.0.18")
PORT = int(os.getenv("MQTT_PORT", "1883"))

PASOS = [
    ("Ingresar una pieza",                        "asrs/solicitud", {"accion": "ingresar", "codigo": "PRUEBA-1"}),
    ("Ingresar otra pieza",                       "asrs/solicitud", {"accion": "ingresar", "codigo": "PRUEBA-2"}),
    ("Extraer el casillero 1",                    "asrs/solicitud", {"accion": "extraer", "casillero": 1}),
    ("Extraer de nuevo el 1 (ya esta libre)",     "asrs/solicitud", {"accion": "extraer", "casillero": 1}),
    ("Solicitud sin casillero (invalida)",        "asrs/solicitud", {"accion": "extraer"}),
    ("El robot reporta un ERROR",                 "asrs/estado",    "ERROR"),
]


def crear_cliente():
    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="simulador-asrs")
    except AttributeError:
        return mqtt.Client(client_id="simulador-asrs")


def main():
    client = crear_cliente()
    listo = threading.Event()

    def on_connect(c, u, flags, rc, *extra):
        c.subscribe("asrs/#", qos=1)
        listo.set()

    def robot_responde():
        client.publish("asrs/estado", "MOVIENDO", qos=1)
        time.sleep(1.0)
        client.publish("asrs/estado", "IDLE", qos=1)

    def on_message(c, u, msg):
        texto = msg.payload.decode("utf-8", errors="replace")
        print(f"   [{msg.topic}] {texto}" + ("  (retenido)" if msg.retain else ""))
        if msg.topic == "asrs/cmd":   # papel del ESP32
            threading.Thread(target=robot_responde, daemon=True).start()

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(HOST, PORT, keepalive=30)
    client.loop_start()
    listo.wait(5)
    time.sleep(1)

    for i, (titulo, topic, dato) in enumerate(PASOS, 1):
        print(f"\n{i}) {titulo}")
        client.publish(topic, dato if isinstance(dato, str) else json.dumps(dato), qos=1)
        time.sleep(3)   # da tiempo a que el robot simulado termine (MOVIENDO -> IDLE)

    print("\nFin de la prueba")
    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
