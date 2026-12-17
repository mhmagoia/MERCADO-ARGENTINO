"""Estado de las fuentes y carga de archivos propios de la pestaña Agro mundial."""
import pandas as pd
import streamlit as st

from mundo_csv import leer_csv
from mundo_datos import GRANOS
from mundo_fuentes import ACTIVOS

VERSION = 1


def cargar_datos(subidos):
    """Sube un CSV de Investing, Yahoo o TradingView para un activo. Queda en la sesión; para dejarlo fijo, va a la
    carpeta datos/ del repositorio con el nombre soja.csv, trigo.csv, maiz.csv, oro.csv o sp500.csv."""
    with st.expander("Cargar datos propios (CSV de Investing, Yahoo o TradingView)"):
        st.caption("El archivo se usa como historial y se completa con los datos en vivo cuando existan. En Investing: "
                   "Datos históricos, frecuencia mensual o diaria, «Descargar datos». Dura lo que dure la sesión; para dejarlo "
                   "fijo, subí el mismo archivo a la carpeta datos/ del repositorio (soja.csv, trigo.csv, maiz.csv, oro.csv, sp500.csv).")
        c1, c2, c3 = st.columns([2, 2, 3])
        n = c1.selectbox("Activo", list(ACTIVOS), key="u_activo")
        unidad = c2.radio("Unidad del archivo", ["Centavos por bushel", "USD por tonelada"] if n in GRANOS else ["Tal como viene"], key="u_unidad")
        f = c3.file_uploader("Archivo CSV", type=["csv", "txt"], key="u_archivo")
        if f is not None:
            try:
                s = leer_csv(f.getvalue())
                if n in GRANOS and unidad.startswith("Centavos"):
                    s = s * ACTIVOS[n][1]
                subidos[n] = s
                st.success(f"{n}: {len(s)} datos cargados, de {s.index[0]:%d/%m/%Y} a {s.index[-1]:%d/%m/%Y}.")
            except Exception as e:
                st.error(f"No pude leer el archivo: {e}")
        if subidos:
            st.caption("Cargados en esta sesión: " + ", ".join(f"{k} ({len(v)} datos)" for k, v in subidos.items()))
            if st.button("Quitar los archivos cargados", key="u_quitar"):
                subidos.clear()


def estado_fuentes(store, infos, clave_fred):
    """Tabla con el estado de cada fuente en vivo, el último dato y el motivo de cada falla."""
    filas = []
    for k, e in store.items():
        s = e["serie"]
        if e["pendiente"] and s is None:
            estado = "Actualizando…"
        elif s is not None and e["err"] is None:
            estado = "En vivo"
        elif s is not None:
            estado = "Desactualizado: falló la última actualización"
        else:
            estado = "Sin datos en vivo"
        filas.append({"Serie": k, "Estado": estado, "Último dato": f"{s.index[-1]:%d/%m/%Y}" if s is not None and len(s) else "—",
                      "Detalle": e["err"] or ""})
    df = pd.DataFrame(filas)
    problemas = bool((df["Estado"] != "En vivo").any())
    with st.expander("Estado de las fuentes en vivo" + (" · hay fuentes con problemas" if problemas else ""), expanded=problemas):
        st.dataframe(df, hide_index=True)
        resumen = [f"{n}: " + (f"{i['origen']}, último dato {i['ultimo']:%d/%m/%Y}" if i else "sin datos") for n, i in infos.items()]
        st.caption(" · ".join(resumen))
        if (df["Detalle"] != "").any() and not clave_fred:
            st.info("Si FRED falla, creá una clave gratuita en fred.stlouisfed.org (My Account, API Keys) y guardala en los "
                    "Secrets de Streamlit como FRED_API_KEY = \"tu_clave\": usa la API oficial y es más estable.")

# FIN mundo_carga.py
