from decimal import Decimal
from pathlib import Path

import pandas as pd

CARPETA = Path(__file__).resolve().parent
FUENTE = "https://www.datos.gob.mx/dataset/sistema_urbano_nacional/resource/397cae2d-6674-4dff-93ad-b3d55e507a89"
FUENTE_HISTORICA = "https://www.gob.mx/conapo/documentos/sistema-urbano-nacional-2020"
ANIOS = [1980, 1990, 2000, 2010]
VARIABLES = ["pob_hace_40", "pob_hace_30", "pob_hace_20", "pob_hace_10"]
CLASES = {0: "Menos de 100 mil", 1: "100 mil a 999 999", 2: "1 millón o más"}


def clase_poblacion(poblacion):
    return (poblacion.ge(100_000).astype(int) + poblacion.ge(1_000_000).astype(int))


def leer_datos():
    catalogo = pd.read_csv(CARPETA / "SUN_2020.csv", dtype={"cve_cd": "string"}, encoding="utf-8-sig")
    catalogo = catalogo.dropna(subset=["cve_cd", "nom_cd", "pob_2020"]).copy()
    catalogo["cve_cd"] = catalogo["cve_cd"].map(lambda clave: f"{Decimal(clave):05.2f}")
    catalogo["pob_2020"] = pd.to_numeric(catalogo["pob_2020"], errors="raise")
    historico = pd.read_csv(CARPETA / "historico_sun.csv", dtype={"cve_cd": "string"})
    for anio in range(1950, 2030, 10):
        nombre = f"pob_{anio}"
        poblacion = pd.to_numeric(historico[nombre], errors="coerce")
        historico[nombre] = poblacion.where(poblacion.gt(0))

    serie = catalogo.merge(historico, on="cve_cd", how="left", validate="one_to_one",
                           suffixes=("", "_registro"))
    if not serie["pob_2020"].eq(serie["pob_2020_registro"]).all():
        raise ValueError("Hay claves con población de 2020 distinta en las dos fuentes.")
    return serie.drop(columns="pob_2020_registro"), historico


def corte(datos, anio):
    """Convierte las 4 poblaciones anteriores a nombres relativos al año objetivo."""
    columnas = [f"pob_{anio - retraso}" for retraso in (40, 30, 20, 10)]
    objetivo = f"pob_{anio}"
    muestra = datos.loc[datos[objetivo].ge(15_000) & datos[columnas[-1]].notna(),
                        ["cve_cd", *columnas, objetivo]].copy()
    muestra = muestra.rename(columns=dict(zip(columnas, VARIABLES)))
    muestra["clase"] = clase_poblacion(muestra[objetivo])
    return muestra.reset_index(drop=True)
