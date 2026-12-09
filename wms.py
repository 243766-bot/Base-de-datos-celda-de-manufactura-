"""
WMS del ASRS - logica de inventario con MySQL.
Decide que casillero esta libre, registra hora de entrada y entrega coordenadas.

Instalacion (una sola vez):   pip install mysql-connector-python
Configuracion: variables de entorno WMS_DB_HOST, WMS_DB_USER, WMS_DB_PASSWORD, WMS_DB_NAME
"""
import json
import os
from pathlib import Path

import mysql.connector

CONFIG = {
    "host": os.getenv("WMS_DB_HOST", "localhost"),
    "user": os.getenv("WMS_DB_USER", "root"),
    "password": os.getenv("WMS_DB_PASSWORD", ""),
    "database": os.getenv("WMS_DB_NAME", "wms_asrs"),
}
SCHEMA = Path(__file__).with_name("schema.sql")
# Cuantos casilleros usa el modulo (el esquema crea 10; si el equipo define 9, basta cambiar esto)
NUM_CASILLEROS = int(os.getenv("WMS_NUM_CASILLEROS", "10"))


def crear_base_de_datos():
    """Ejecuta schema.sql (crea la BD y las tablas si no existen)."""
    cfg = {k: v for k, v in CONFIG.items() if k != "database"}
    con = mysql.connector.connect(**cfg)
    cur = con.cursor()
    for sentencia in SCHEMA.read_text(encoding="utf-8").split(";"):
        if sentencia.strip():
            cur.execute(sentencia)
    con.commit()
    cur.close()
    con.close()


def conectar():
    return mysql.connector.connect(**CONFIG)


def _coord(f):
    num = lambda v: float(v) if v is not None else None
    return {"theta1": num(f["theta1_deg"]), "theta2": num(f["theta2_deg"]), "z": num(f["z_mm"])}


def estado_estanteria(con):
    """Lista para el mapa del HMI de Ozuna (rojo = ocupado, verde = libre)."""
    cur = con.cursor(dictionary=True)
    cur.execute("SELECT id, estado, pieza_id, hora_entrada FROM casilleros WHERE id <= %s ORDER BY id",
                (NUM_CASILLEROS,))
    filas = cur.fetchall()
    cur.close()
    # Cierra la transaccion implicita que abre el SELECT: sin esto la siguiente
    # orden falla con "Transaction already in progress" y la conexion larga
    # seguiria viendo datos viejos de la base.
    con.commit()
    for f in filas:
        f["hora_entrada"] = f["hora_entrada"].isoformat() if f["hora_entrada"] else None
    return filas


def ingresar_pieza(con, codigo=None, origen="HMI"):
    """Busca el primer casillero LIBRE, lo marca ocupado y devuelve la orden para el ESP32."""
    cur = con.cursor(dictionary=True)
    try:
        con.start_transaction()
        # FOR UPDATE bloquea la fila: dos ordenes simultaneas no pueden tomar el mismo casillero
        cur.execute("SELECT * FROM casilleros WHERE estado='LIBRE' AND id <= %s ORDER BY id LIMIT 1 FOR UPDATE",
                    (NUM_CASILLEROS,))
        libre = cur.fetchone()
        if libre is None:
            con.rollback()
            return {"ok": False, "error": "Estanteria llena"}
        cur.execute("INSERT INTO piezas (codigo) VALUES (%s)", (codigo,))
        pieza_id = cur.lastrowid
        cur.execute(
            "UPDATE casilleros SET estado='OCUPADO', pieza_id=%s, hora_entrada=NOW() WHERE id=%s",
            (pieza_id, libre["id"]),
        )
        cur.execute(
            "INSERT INTO movimientos (casillero_id, pieza_id, tipo, origen) "
            "VALUES (%s, %s, 'ENTRADA', %s)",
            (libre["id"], pieza_id, origen),
        )
        con.commit()
        return {"ok": True, "accion": "guardar", "casillero": libre["id"],
                "pieza_id": pieza_id, "coord": _coord(libre)}
    except Exception:
        con.rollback()
        raise
    finally:
        cur.close()


def registrar_ingreso(con, casillero, codigo=None, origen="HMI"):
    """Marca como ocupado un casillero ya elegido (por la HMI) una vez que el robot termino."""
    cur = con.cursor(dictionary=True)
    try:
        con.start_transaction()
        cur.execute("SELECT * FROM casilleros WHERE id=%s AND id <= %s FOR UPDATE",
                    (casillero, NUM_CASILLEROS))
        fila = cur.fetchone()
        if fila is None:
            con.rollback()
            return {"ok": False, "error": f"El casillero {casillero} no existe"}
        if fila["estado"] != "LIBRE":
            con.rollback()
            return {"ok": False, "error": f"El casillero {casillero} esta {fila['estado']}"}
        cur.execute("INSERT INTO piezas (codigo) VALUES (%s)", (codigo,))
        pieza_id = cur.lastrowid
        cur.execute(
            "UPDATE casilleros SET estado='OCUPADO', pieza_id=%s, hora_entrada=NOW() WHERE id=%s",
            (pieza_id, casillero),
        )
        cur.execute(
            "INSERT INTO movimientos (casillero_id, pieza_id, tipo, origen) "
            "VALUES (%s, %s, 'ENTRADA', %s)",
            (casillero, pieza_id, origen),
        )
        con.commit()
        return {"ok": True, "accion": "guardar", "casillero": casillero,
                "pieza_id": pieza_id, "coord": _coord(fila)}
    except Exception:
        con.rollback()
        raise
    finally:
        cur.close()


def extraer_pieza(con, casillero, origen="HMI"):
    """Libera el casillero indicado y devuelve la orden de extraccion para el ESP32."""
    cur = con.cursor(dictionary=True)
    try:
        con.start_transaction()
        cur.execute("SELECT * FROM casilleros WHERE id=%s FOR UPDATE", (casillero,))
        fila = cur.fetchone()
        if fila is None:
            con.rollback()
            return {"ok": False, "error": f"El casillero {casillero} no existe"}
        if fila["estado"] != "OCUPADO":
            con.rollback()
            return {"ok": False, "error": f"El casillero {casillero} esta {fila['estado']}"}
        cur.execute(
            "UPDATE casilleros SET estado='LIBRE', pieza_id=NULL, hora_entrada=NULL WHERE id=%s",
            (casillero,),
        )
        cur.execute(
            "INSERT INTO movimientos (casillero_id, pieza_id, tipo, origen) "
            "VALUES (%s, %s, 'SALIDA', %s)",
            (casillero, fila["pieza_id"], origen),
        )
        con.commit()
        return {"ok": True, "accion": "extraer", "casillero": casillero,
                "pieza_id": fila["pieza_id"], "coord": _coord(fila)}
    except Exception:
        con.rollback()
        raise
    finally:
        cur.close()


def procesar_comando(con, mensaje_json):
    """Traduce el JSON que manda el HMI (por MQTT) en una operacion del WMS.
       Ejemplos de entrada:
         {"accion": "ingresar", "codigo": "ABC"}
         {"accion": "extraer", "casillero": 3}
    """
    try:
        msg = json.loads(mensaje_json)
        if msg.get("accion") == "ingresar":
            return ingresar_pieza(con, msg.get("codigo"))
        if msg.get("accion") == "extraer":
            return extraer_pieza(con, int(msg["casillero"]))
        return {"ok": False, "error": "Accion desconocida"}
    except (ValueError, KeyError, TypeError) as e:
        return {"ok": False, "error": f"Mensaje invalido: {e}"}


if __name__ == "__main__":
    # Prueba rapida sin hardware: python wms.py
    crear_base_de_datos()
    con = conectar()
    print("1) Ingreso:", ingresar_pieza(con, "PRUEBA-1", origen="PRUEBA"))
    print("2) Ingreso:", ingresar_pieza(con, "PRUEBA-2", origen="PRUEBA"))
    print("3) Via JSON:", procesar_comando(con, '{"accion":"extraer","casillero":1}'))
    print("4) Extraer casillero vacio:", extraer_pieza(con, 1))
    for c in estado_estanteria(con)[:3]:
        print("  ", c)
    con.close()
