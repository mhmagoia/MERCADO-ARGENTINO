"""Fuentes en vivo de la pestaña Agro mundial (Yahoo Finance y FRED): caché por serie, reintentos y aviso de datos viejos."""
import io
import time
from concurrent.futures import ThreadPoolExecutor, wait

import pandas as pd
import requests
import streamlit as st

VERSION = 3
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
DESDE = "1980-01-01"
# nombre: (símbolo de Yahoo, factor a la unidad mostrada, serie de respaldo en FRED, unidad)
# Chicago cotiza en centavos de USD por bushel: soja y trigo 36,7437 bu/t y maíz 39,3683 bu/t -> USD por tonelada.
ACTIVOS = {"Soja": ("ZS=F", 0.367437, "PSOYBUSDM", "USD/t"), "Trigo": ("ZW=F", 0.367437, "PWHEAMTUSDM", "USD/t"),
           "Maíz": ("ZC=F", 0.393683, "PMAIZMTUSDM", "USD/t"), "Oro": ("GC=F", 1.0, None, "USD/oz"),
           "S&P 500": ("^GSPC", 1.0, "SP500", "pts")}
FRED = {"IPC": "CPIAUCNS", "IPP": "PPIACO", "Fed": "DFF", "UST2": "DGS2", "UST10": "DGS10", "Spread": "T10Y2Y",
        "Real10": "DFII10", "BE10": "T10YIE", "Desempleo": "UNRATE", "Dolar": "DTWEXBGS"}
COLORES = {"Soja": "#17A673", "Trigo": "#F59E0B", "Maíz": "#6D4AFF", "Oro": "#D4A017", "S&P 500": "#2457E6"}
TTL_YAHOO, TTL_FRED, REINTENTO = 300, 3600, 120


def _fred(id_, clave=None):
    """Con clave gratuita de FRED (secreto FRED_API_KEY) usa la API oficial; sin clave, el CSV público."""
    if clave:
        r = requests.get("https://api.stlouisfed.org/fred/series/observations", headers=UA, timeout=(8, 25),
                         params={"series_id": id_, "api_key": clave, "file_type": "json", "observation_start": DESDE})
        r.raise_for_status()
        s = pd.Series({pd.Timestamp(o["date"]): pd.to_numeric(o["value"], errors="coerce") for o in r.json()["observations"]},
                      dtype="float64")
        return s.dropna().sort_index()
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": id_, "cosd": DESDE}, headers=UA, timeout=(8, 25))
    r.raise_for_status()
    d = pd.read_csv(io.StringIO(r.text))
    d.columns = ["fecha", "valor"]
    d["fecha"], d["valor"] = pd.to_datetime(d["fecha"]), pd.to_numeric(d["valor"], errors="coerce")
    return d.dropna().set_index("fecha")["valor"].sort_index()


def _yahoo_yf(simbolo, factor):
    """Con la librería yfinance, que imita un navegador y suele evitar el rechazo (429) de Yahoo."""
    import yfinance as yf
    h = yf.Ticker(simbolo).history(start=DESDE, interval="1d", auto_adjust=False)
    s = h["Close"].dropna()
    if s.empty:
        raise RuntimeError("sin datos")
    s.index = pd.DatetimeIndex(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated(keep="last")].sort_index().astype("float64") * factor


def _yahoo_directo(simbolo, factor):
    p1, p2 = int(pd.Timestamp(DESDE).timestamp()), int(time.time()) + 86400
    ultimo = "sin respuesta"
    for host in ("query1", "query2"):
        try:
            r = requests.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{simbolo}", headers=UA, timeout=12,
                             params={"period1": p1, "period2": p2, "interval": "1d", "events": "history"})
            if r.status_code == 200:
                res = r.json()["chart"]["result"][0]
                zona = (res.get("meta") or {}).get("exchangeTimezoneName") or "UTC"
                idx = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(zona).tz_localize(None).normalize()
                s = pd.Series(res["indicators"]["quote"][0]["close"], index=idx, dtype="float64").dropna()
                s = s[~s.index.duplicated(keep="last")].sort_index() * factor
                if len(s):
                    return s
            ultimo = f"HTTP {r.status_code}"
        except Exception as e:
            ultimo = f"{type(e).__name__}"
    raise RuntimeError(ultimo)


def _yahoo(simbolo, factor):
    """Yahoo Finance: primero yfinance y, si falla, el servicio directo. Si ambos fallan, informa los dos motivos."""
    try:
        return _yahoo_yf(simbolo, factor)
    except Exception as e1:
        try:
            return _yahoo_directo(simbolo, factor)
        except Exception as e2:
            raise RuntimeError(f"Yahoo: yfinance {type(e1).__name__}; directo {e2}")


def tareas_mundo(clave_fred=None):
    """{clave: (función, segundos de vigencia)}"""
    t = {}
    for n, (sim, fac, fred, _) in ACTIVOS.items():
        t[n] = (lambda sim=sim, fac=fac: _yahoo(sim, fac), TTL_YAHOO)
        if fred:
            t[f"FMI {n}"] = (lambda fred=fred: _fred(fred, clave_fred), TTL_FRED)
    for n, i in FRED.items():
        t[n] = (lambda i=i: _fred(i, clave_fred), TTL_FRED)
    return t


@st.cache_resource
def _store():
    return {}  # clave -> {serie, ok_ts, err, err_ts, pendiente}; lo comparten todas las sesiones


@st.cache_resource
def _pool():
    return ThreadPoolExecutor(8)


def _correr(e, fn):
    try:
        e["serie"], e["ok_ts"], e["err"] = fn(), time.time(), None
    except Exception as ex:
        e["err"], e["err_ts"] = f"{type(ex).__name__}: {ex}", time.time()
    finally:
        e["pendiente"] = False


def forzar():
    """Marca todas las series como vencidas: se vuelven a pedir ya (si fallan, queda el último dato bueno)."""
    for e in _store().values():
        e["ok_ts"], e["err"] = None, None


def obtener(tareas, espera=12):
    """Lanza en paralelo las series vencidas y espera como máximo 'espera' segundos. Lo que no llegue a tiempo sigue
    en segundo plano y aparece en la próxima actualización. Si una descarga falla, se conserva el último dato bueno
    y se reintenta recién a los 2 minutos. Nunca falla: el detalle de cada fuente queda en la entrada de la serie."""
    store, pool, ahora, futuros = _store(), _pool(), time.time(), []
    for clave, (fn, ttl) in tareas.items():
        e = store.setdefault(clave, {"serie": None, "ok_ts": None, "err": None, "err_ts": 0.0, "pendiente": False})
        vencido = e["ok_ts"] is None or ahora - e["ok_ts"] > ttl
        if vencido and not e["pendiente"] and (e["err"] is None or ahora - e["err_ts"] > REINTENTO):
            e["pendiente"] = True
            futuros.append(pool.submit(_correr, e, fn))
    if futuros:
        wait(futuros, timeout=espera)
    return {k: store[k] for k in tareas}

# FIN mundo_fuentes.py
