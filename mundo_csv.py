"""Lectura de archivos de cotizaciones (Investing, Yahoo, TradingView o el formato propio) a una serie de pandas."""
import io
import re

import pandas as pd

VERSION = 1
FECHAS = ("fecha", "date", "time", "datetime", "observation_date", "periodo")
VALORES = ("último", "ultimo", "price", "close", "cierre", "adj close", "adj_close", "valor", "value", "last", "precio")


def _num(x, es):
    """'1.234,50' (español) o '1,234.50' (inglés) -> float."""
    s = re.sub(r"[%$\s\xa0]", "", str(x))
    if s in ("", "-", "nan", "None", "."):
        return float("nan")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if (es or not re.fullmatch(r"-?\d{1,3}(,\d{3})+", s)) else s.replace(",", "")
    elif "." in s and es and re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return float("nan")


def _fechas(col):
    """(fechas, formato_español). Reconoce 01.05.2026, 01/05/2026, 2026-05-01, 'May 01, 2026' y marcas de tiempo."""
    c = col.astype(str).str.strip()
    if c.str.fullmatch(r"\d{9,13}").all():
        v = pd.to_numeric(c)
        return pd.to_datetime(v, unit="ms" if v.max() > 1e11 else "s"), False
    for fmt, es in (("%d.%m.%Y", True), ("%d/%m/%Y", True), ("%Y-%m-%d", False), ("%Y-%m-%d %H:%M:%S", False),
                    ("%b %d, %Y", False), ("%B %d, %Y", False)):
        f = pd.to_datetime(c, format=fmt, errors="coerce")
        if f.notna().mean() > 0.9:
            return f, es
    f = pd.to_datetime(c, errors="coerce", utc=True).dt.tz_localize(None)
    return f, False


def leer_csv(contenido):
    """bytes o texto -> Series (fecha -> precio). Separador coma, punto y coma o tabulación."""
    txt = contenido.decode("utf-8-sig", errors="replace") if isinstance(contenido, bytes) else contenido
    try:
        df = pd.read_csv(io.StringIO(txt), sep=None, engine="python", dtype=str)
    except Exception:
        df = pd.read_csv(io.StringIO(txt), dtype=str)
    cols = {str(c).strip().lower(): c for c in df.columns}
    cf = next((cols[k] for k in FECHAS if k in cols), df.columns[0])
    cv = next((cols[k] for k in VALORES if k in cols), df.columns[1] if len(df.columns) > 1 else None)
    if cv is None:
        raise ValueError("no encontré la columna de precios")
    fechas, es = _fechas(df[cf])
    s = pd.Series([_num(x, es) for x in df[cv]], index=fechas).dropna()
    s = s[s.index.notna()]
    if s.empty:
        raise ValueError("el archivo no tiene datos válidos")
    return s[~s.index.duplicated(keep="last")].sort_index()

# FIN mundo_csv.py
