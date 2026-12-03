import json

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score

from datos import CARPETA, CLASES, VARIABLES, clase_poblacion, corte, leer_datos

ANIOS_ENTRENAMIENTO = (1990, 2000, 2010)


def main():
    catalogo, historico = leer_datos()
    cortes = {anio: corte(historico, anio) for anio in ANIOS_ENTRENAMIENTO}
    entrenamiento = pd.concat(cortes.values(), ignore_index=True)
    prueba = corte(catalogo, 2020)
    x_train = entrenamiento[VARIABLES]
    x_test = prueba[VARIABLES]
    y_test = prueba["clase"]

    modelo = RandomForestClassifier(
        n_estimators=300, max_depth=7, min_samples_leaf=2,
        class_weight="balanced_subsample", random_state=42, n_jobs=1,
    )
    modelo.fit(x_train, entrenamiento["clase"])
    predicciones = modelo.predict(x_test)
    persistencia = clase_poblacion(x_test["pob_hace_10"])
    matriz = confusion_matrix(y_test, predicciones, labels=list(CLASES))
    transiciones = persistencia.ne(y_test)

    resumen = {
        "accuracy": float(accuracy_score(y_test, predicciones)),
        "accuracy_balanceada": float(balanced_accuracy_score(y_test, predicciones)),
        "f1_macro": float(f1_score(y_test, predicciones, average="macro")),
        "accuracy_mayoritaria": float(y_test.value_counts(normalize=True).max()),
        "accuracy_persistencia": float(accuracy_score(y_test, persistencia)),
        "catalogo": len(catalogo),
        "entrenamiento": len(entrenamiento),
        "cortes": {anio: len(datos) for anio, datos in cortes.items()},
        "prueba": len(prueba),
        "aciertos": int((y_test == predicciones).sum()),
        "transiciones": int(transiciones.sum()),
        "transiciones_acertadas": int((transiciones & y_test.eq(predicciones)).sum()),
        "matriz": matriz.tolist(),
    }

    joblib.dump(modelo, CARPETA / "modelo_sun.pkl", compress=3)
    (CARPETA / "metricas.json").write_text(
        json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    errores = prueba.loc[y_test.ne(predicciones), ["cve_cd", *VARIABLES, "pob_2020", "clase"]].copy()
    errores["prediccion"] = predicciones[y_test.ne(predicciones)]
    errores = errores.merge(catalogo[["cve_cd", "nom_cd"]], on="cve_cd", validate="one_to_one")
    print(f"Catálogo oficial: {len(catalogo)} ciudades")
    print(f"Entrenamiento: {len(entrenamiento)} observaciones ciudad-año {resumen['cortes']}")
    print(f"Prueba temporal 2020: {len(prueba)} ciudades con población registrada en 2010")
    print(f"Accuracy: {resumen['accuracy']:.2%} ({resumen['aciertos']}/{len(prueba)})")
    print(f"Accuracy balanceada: {resumen['accuracy_balanceada']:.2%}")
    print(f"F1 macro: {resumen['f1_macro']:.3f}")
    print(f"Clase mayoritaria: {resumen['accuracy_mayoritaria']:.2%}")
    print(f"Persistencia 2010: {resumen['accuracy_persistencia']:.2%}")
    print(f"Cambios de rango detectados: {resumen['transiciones_acertadas']}/{resumen['transiciones']}")
    print(matriz)
    print(errores[["cve_cd", "nom_cd", "pob_2020", "clase", "prediccion"]].to_string(index=False))
    print("Exportados: modelo_sun.pkl y metricas.json")


if __name__ == "__main__":
    main()
