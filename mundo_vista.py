"""Pestaña Agro mundial: Chicago, oro y S&P 500; inflación, tasas y dólar de EEUU; y precios reales."""
import pandas as pd
import streamlit as st

from calculos import hoy
from estilo import MESES
from mundo_carga import cargar_datos, estado_fuentes
from mundo_datos import anual, en_escala, info_activo, info_indice, interanual, mensual, recorte
from mundo_fuentes import ACTIVOS, COLORES, obtener, tareas_mundo
from mundo_real import vista_real
from ui import AZUL, INDIGO, NARANJA, VERDE, fmt, grafico, tarjetas

VERSION = 3
PERIODOS = {"1 año": 1, "5 años": 5, "10 años": 10, "20 años": 20, "Máximo": None}
ICONOS = {"Soja": "barras", "Trigo": "barras", "Maíz": "barras", "Oro": "dolar", "S&P 500": "tendencia"}
TASAS = [("Fed", "Tasa de la Fed (fondos federales)", 2, "%", "banco"), ("UST2", "Tesoro a 2 años", 2, "%", "tendencia"),
         ("UST10", "Tesoro a 10 años", 2, "%", "tendencia"), ("Spread", "Curva 10 años menos 2 años", 2, " pp", "barras"),
         ("Real10", "Tasa real a 10 años (TIPS)", 2, "%", "porcentaje"), ("BE10", "Inflación esperada a 10 años", 2, "%", "pulso"),
         ("Desempleo", "Desempleo", 1, "%", "calendario"), ("Dolar", "Dólar amplio (índice)", 1, "", "globo")]


def _clave_fred():
    try:
        return st.secrets.get("FRED_API_KEY")
    except Exception:
        return None


def _fecha(i):
    u = i["ultimo"]
    return f"{u:%d/%m/%Y}" if i["diaria"] is not None else f"{MESES[u.month - 1]}-{u.year}"


def _viejo(i):
    return (pd.Timestamp(hoy()) - i["ultimo"]).days > (7 if i["diaria"] is not None else 45)


def vista_mundo(safe):
    clave = _clave_fred()
    store = safe("Fuentes del mundo (Yahoo, FRED)", obtener, tareas_mundo(clave)) or {}
    S = {k: e["serie"] for k, e in store.items() if e["serie"] is not None}
    subidos = st.session_state.setdefault("m_subidos", {})
    c1, c2, c3, c4 = st.columns([3, 2, 2, 3])
    anios = PERIODOS[c1.radio("Período", list(PERIODOS), index=3, horizontal=True, key="m_per")]
    escala = c2.radio("Escala", ["Diario", "Mensual", "Anual"], index=1, horizontal=True, key="m_esc")
    vista = c3.radio("Vista", ["Precio", "Base 100"], horizontal=True, key="m_vista")
    fmi = c4.radio("Granos", ["Chicago (diario)", "FMI (mensual, desde 1980)"], horizontal=True, key="m_fuente").startswith("FMI")
    cargar_datos(subidos)
    infos = {n: info_activo(S, n, fmi, subidos) for n in ACTIVOS}
    estado_fuentes(store, infos, clave)
    vivos = {n: i for n, i in infos.items() if i}
    if not vivos:
        st.warning("No hay datos de cotizaciones: las fuentes en vivo no respondieron y falta el historial (subí datos_base.py o la "
                   "carpeta datos/ al repositorio). Mirá el estado de las fuentes o cargá un CSV propio.")
    items = []
    for n, i in vivos.items():
        s = i["diaria"] if i["diaria"] is not None else i["mensual"]
        d = (s.iloc[-1] / s.iloc[-2] - 1) * 100 if len(s) > 1 else None
        marca = "" if i["origen"] == "en vivo" and not _viejo(i) else f" · {i['origen']}{', desactualizado' if _viejo(i) else ''}"
        items.append((f"{n} ({ACTIVOS[n][3]}){marca}", fmt(s.iloc[-1], 0 if s.iloc[-1] >= 1000 else 1), d, ICONOS[n]))
    if items:
        tarjetas("Cotizaciones de Chicago, oro y S&P 500", items, AZUL, "tendencia")
        st.caption("Último dato: " + " · ".join(f"{n} {_fecha(i)}" for n, i in vivos.items()) + ". La flecha es la variación "
                   "del último período (día o mes, según la serie). Chicago: futuros del primer vencimiento (CBOT) en USD por "
                   "tonelada. Lo que figura como «archivo» o «desactualizado» se completa solo apenas llegue el dato nuevo.")
    series, sin_diario = {}, []
    for n, i in vivos.items():
        s, nota = en_escala(i, escala)
        series[n] = recorte(s, anios)
        if nota:
            sin_diario.append(n)
    if sin_diario:
        st.caption("Sin datos diarios para " + ", ".join(sin_diario) + ": se muestran mensuales.")
    if series and vista == "Base 100":
        grafico({n: s / s.iloc[0] * 100 for n, s in series.items()}, "Cotizaciones comparadas (base 100 al inicio del período)", COLORES, y="índice")
    elif series:
        g = {n: series[n] for n in ("Soja", "Trigo", "Maíz") if n in series}
        if g:
            grafico(g, "Granos: USD por tonelada" + (" (FMI)" if fmi else " (Chicago)"), COLORES, y="USD/t")
        a, b = st.columns(2)
        with a:
            if "Oro" in series:
                grafico({"Oro": series["Oro"]}, "Oro: USD por onza", COLORES, y="USD/oz")
        with b:
            if "S&P 500" in series:
                grafico({"S&P 500": series["S&P 500"]}, "S&P 500: puntos", COLORES)

    def esc(s):  # escala de las series diarias de tasas y dólar
        return recorte(mensual(s) if escala == "Mensual" else anual(s) if escala == "Anual" else s, anios)
    inf, indices = [], {k: info_indice(S, k, subidos) for k in ("IPC", "IPP")}
    for k, nom, ic in (("IPC", "IPC consumidor (CPI-U)", "pulso"), ("IPP", "IPP de commodities", "barras")):
        i = indices[k]
        if i and len(i["mensual"]) > 13:
            m, u = i["mensual"], i["mensual"].index[-1]
            marca = (f"{MESES[u.month - 1]}-{u.year}" + ("" if i["origen"] == "en vivo" else f", {i['origen']}")
                     + (", desactualizado" if (pd.Timestamp(hoy()) - u).days > 75 else ""))
            inf += [(f"{nom} · interanual ({marca})", fmt((m.iloc[-1] / m.iloc[-13] - 1) * 100, 1, suf="%"),
                     (m.iloc[-1] / m.iloc[-2] - 1) * 100, ic), (f"{nom} · índice", fmt(m.iloc[-1], 1), None, "banco")]
    if inf:
        tarjetas("Inflación de EEUU (la flecha es la variación del último mes)", inf, NARANJA, "pulso")
    tas = [(nom, fmt(S[k].iloc[-1], dec, suf=suf), None, ic) for k, nom, dec, suf, ic in TASAS if k in S]
    if tas:
        tarjetas("Tasas, dólar y empleo de EEUU", tas, VERDE, "porcentaje")
        if "UST10" in S:
            st.caption(f"Tasas y curva al {S['UST10'].index[-1]:%d/%m/%Y}; inflación y desempleo según el último mes publicado por FRED.")
    else:
        st.info("Sin datos de tasas, dólar y empleo de EEUU: FRED no respondió (ver el estado de las fuentes). Aparecen solos apenas lleguen.")
    a, b = st.columns(2)
    with a:
        ser = {nom: recorte(interanual(indices[k]["mensual"]), anios)
               for k, nom in (("IPC", "IPC consumidor"), ("IPP", "IPP de commodities")) if indices[k]}
        if ser:
            grafico(ser, "Inflación de EEUU: variación interanual (%)", {"IPC consumidor": NARANJA, "IPP de commodities": INDIGO}, y="%")
    with b:
        ser = {nom: esc(S[k]) for k, nom in (("UST10", "Tesoro 10 años"), ("UST2", "Tesoro 2 años"), ("Fed", "Tasa de la Fed")) if k in S}
        if ser:
            grafico(ser, "Tasas de EEUU (%)", {"Tesoro 10 años": AZUL, "Tesoro 2 años": VERDE, "Tasa de la Fed": NARANJA}, y="%")
    a, b = st.columns(2)
    with a:
        if "Dolar" in S:
            grafico({"Dólar amplio": esc(S["Dolar"])}, "Dólar amplio: índice", {"Dólar amplio": AZUL})
    with b:
        if "Spread" in S:
            grafico({"10 años − 2 años": esc(S["Spread"])}, "Curva de tasas: 10 años menos 2 años (pp)", {"10 años − 2 años": INDIGO}, y="pp")
    vista_real(S, subidos, fmi, anios, escala)

# FIN mundo_vista.py
