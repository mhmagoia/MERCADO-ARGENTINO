"""Último operado en tiempo real de soja, maíz y trigo del visor de A3 Mercados, por conexión WebSocket."""
import json
import re
import time
from datetime import datetime

import requests
import streamlit as st

from calculos import TZ
from granos_datos import MESES

VERSION = 1
URL_PAGINA = "https://matbarofex.primary.ventures/fyo/futurosagropecuarios"
URL_WS = "wss://matbarofex.primary.ventures/ws?session_id=&conn_id="
ORIGEN = "https://matbarofex.primary.ventures"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
SIGLA = {"soja": "SOJ", "maiz": "MAI", "trigo": "TRI"}
MES_ABR = {v: k for k, v in MESES.items()}
_MEMO = {"err": None, "ts": 0.0}  # última falla: se recuerda 2 minutos para no demorar cada actualización


def simbolos_de(a3):
    """Contratos de soja, maíz y trigo que listó el CEM: ((cultivo, año, mes), ...)."""
    return tuple((c, y, m) for c in SIGLA for (y, m) in sorted(a3["ajuste"].get(c, {})))


def topico(c, y, m):
    """('soja', 2026, 11) -> md.rx_DDA_SOJ_ROS_NOV26"""
    return f"md.rx_DDA_{SIGLA[c]}_ROS_{MES_ABR[m]}{y % 100:02d}"


def registro(txt):
    """'M:rx_DDA_SOJ_ROS_NOV26|id|VolC|Compra|Venta|VolV|Últ|Var|Var%|...' -> (cultivo, (año, mes), último) o None.
    El orden de campos sigue las columnas del visor (Vol C, Compra, Venta, Vol V, Últ, Var, Var %, ...)."""
    p = txt.split("|")
    m = re.fullmatch(r"M:rx_DDA_(SOJ|MAI|TRI)_ROS_([A-Z]{3})(\d{2})", p[0])
    if not m or m[2] not in MESES:
        return None
    try:
        ultimo = float(p[6])
    except (IndexError, ValueError):
        return None  # todavía sin operaciones
    return next(c for c, s in SIGLA.items() if s == m[1]), (2000 + int(m[3]), MESES[m[2]]), ultimo


def _procesar(msg, precios, estado):
    try:
        items = json.loads(msg) if msg.startswith("[") else [msg]
    except ValueError:
        return
    for it in items:
        if not isinstance(it, str):
            continue
        if it.startswith("X:"):
            try:
                d = json.loads(it[2:])
            except ValueError:
                continue
            if d.get("t") == "fixstatus":
                estado["valor"] = (d.get("d") or {}).get("status")
        elif it.startswith("M:"):
            r = registro(it)
            if r:
                precios.setdefault(r[0], {})[r[1]] = r[2]


def _consultar(contratos):
    import websocket  # paquete websocket-client
    ses = requests.Session()
    ses.headers["User-Agent"] = UA
    ses.get(URL_PAGINA, timeout=10)  # la página entrega la cookie de sesión que usa la conexión
    cookie = "; ".join(f"{k}={v}" for k, v in ses.cookies.get_dict().items())
    ws = websocket.create_connection(URL_WS, timeout=6, origin=ORIGEN, header=[f"User-Agent: {UA}"],
                                     **({"cookie": cookie} if cookie else {}))
    precios, estado, t0 = {}, {"valor": None}, time.time()
    try:
        ws.send(json.dumps({"_req": "S", "topicType": "md", "topics": [topico(*c) for c in contratos], "replace": False}))
        while time.time() - t0 < 6:
            try:
                msg = ws.recv()
            except websocket.WebSocketTimeoutException:
                break
            if isinstance(msg, str) and msg:
                _procesar(msg, precios, estado)
                if precios:
                    ws.settimeout(1.5)  # ya llegó el estado inicial: esperar solo un rato más
    finally:
        try:
            ws.close()
        except Exception:
            pass
    if not precios and estado["valor"] is None:
        raise RuntimeError("el visor no devolvió datos")
    return {"precios": precios, "estado": estado["valor"], "hora": datetime.now(TZ)}


@st.cache_data(ttl=45, show_spinner=False)
def _cacheado(contratos):
    return _consultar(contratos)


def precios_vivo(contratos):
    """{'precios': {cultivo: {(año, mes): último}}, 'estado': 'online'/'offline', 'hora': datetime}. Si falla, avisa el motivo."""
    if _MEMO["err"] and time.time() - _MEMO["ts"] < 120:
        raise RuntimeError(_MEMO["err"])
    try:
        r = _cacheado(tuple(contratos))
        _MEMO["err"] = None
        return r
    except Exception as e:
        _MEMO["err"], _MEMO["ts"] = f"{type(e).__name__}: {e}", time.time()
        raise RuntimeError(_MEMO["err"])

# FIN vivo_a3.py
