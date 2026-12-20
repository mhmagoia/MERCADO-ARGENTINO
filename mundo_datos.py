"""Series de la pestaña Agro mundial: historial base (carpeta datos/), datos en vivo y archivos propios; escalas y precios reales."""
from pathlib import Path

import pandas as pd
import streamlit as st

from mundo_csv import leer_csv
from mundo_fuentes import ACTIVOS

try:
    import datos_base
except ImportError:
    datos_base = None

VERSION = 3
DIR = Path(__file__).parent / "datos"
ARCHIVOS = {"Soja": "soja", "Trigo": "trigo", "Maíz": "maiz", "Oro": "oro", "S&P 500": "sp500", "IPP": "ipp", "IPC": "ipc"}
GRANOS = ("Soja", "Trigo", "Maíz")


@st.cache_data(ttl=600, show_spinner=False)
def base_archivos():
    """Historial base tal como cotiza el mercado (los granos, en centavos por bushel): carpeta datos/ y, si no está,
    el archivo datos_base.py."""
    out = {}
    for nombre, arch in ARCHIVOS.items():
        f = DIR / f"{arch}.csv"
        try:
            if f.exists():
                out[nombre] = leer_csv(f.read_bytes())
            elif datos_base is not None and arch in datos_base.NOMBRES:
                out[nombre] = leer_csv(datos_base.csv_de(arch))
        except Exception:
            pass
    return out


def base_total(n, subidos):
    """Historial base de 'n': archivo del repositorio (convertido a USD/t en los granos) más lo subido en la sesión."""
    b = base_archivos().get(n)
    if b is not None and n in GRANOS:
        b = b * ACTIVOS[n][1]
    u = subidos.get(n)
    if b is None or u is None:
        return b if u is None else u
    t = pd.concat([b, u]).sort_index()
    return t[~t.index.duplicated(keep="last")]


def mensual(s):
    """Último dato de cada mes (el mes en curso queda con la última cotización)."""
    m = s.groupby(s.index.to_period("M")).last()
    m.index = m.index.to_timestamp()
    return m


def anual(s):
    a = s.groupby(s.index.year).last()
    a.index = pd.to_datetime([f"{y}-01-01" for y in a.index])
    return a


def combinar(base, vivo):
    """Historial base + datos en vivo (el dato en vivo pisa al base). None si no hay nada."""
    partes = [s for s in (base, vivo) if s is not None and len(s)]
    if not partes:
        return None
    t = pd.concat(partes).sort_index()
    t = t[~t.index.duplicated(keep="last")]
    diaria = vivo if vivo is not None and len(vivo) > 30 and vivo.index.to_series().diff().median() < pd.Timedelta(days=5) else None
    return {"mensual": mensual(t), "diaria": diaria, "ultimo": t.index[-1],
            "origen": "en vivo" if vivo is not None and len(vivo) else "archivo"}


def info_activo(S, n, fmi, subidos):
    """S: {clave: serie en vivo}. Granos: Chicago (Yahoo + historial) o FMI (serie propia, no se mezcla con Chicago);
    S&P 500: Yahoo o, si falta, FRED. Devuelve dict con mensual, diaria, ultimo y origen."""
    base = base_total(n, subidos)
    if n in GRANOS:
        if fmi:
            return combinar(None, S.get(f"FMI {n}"))
        vivo = S.get(n)
        if vivo is None and base is None:  # sin Yahoo ni archivo, el FMI es lo único que hay
            r = combinar(None, S.get(f"FMI {n}"))
            return r and {**r, "origen": "FMI (respaldo)"}
        return combinar(base, vivo)
    vivo = S.get(n)
    if vivo is None and n == "S&P 500":
        vivo = S.get("FMI S&P 500")
    return combinar(base, vivo)


def info_indice(S, n, subidos):
    """Índice de precios de EEUU ('IPP' o 'IPC'): FRED en vivo sobre el historial del repositorio (dict de combinar)."""
    return combinar(base_total(n, subidos), S.get(n))


def en_escala(info, escala):
    """(serie, nota). 'Diario' solo si hay datos diarios; si no, se muestra mensual y se avisa."""
    if escala == "Diario":
        if info["diaria"] is not None:
            return info["diaria"], None
        return info["mensual"], "sin datos diarios, se muestra mensual"
    return (anual(info["mensual"]) if escala == "Anual" else info["mensual"]), None


def recorte(s, anios):
    return s if anios is None or s is None or s.empty else s[s.index >= s.index[-1] - pd.DateOffset(years=anios)]


def interanual(m):
    return ((m / m.shift(12) - 1) * 100).dropna()


def deflactar(m, defl, base):
    """Precios constantes del mes 'base': real = nominal × deflactor(base) / deflactor(mes).
    Los meses sin dato del deflactor (los últimos) usan el último disponible."""
    d = defl.reindex(defl.index.union(m.index)).ffill().reindex(m.index)
    b = defl.asof(base)
    b = defl.iloc[0] if pd.isna(b) else b
    return (m * b / d).dropna()

# FIN mundo_datos.py
