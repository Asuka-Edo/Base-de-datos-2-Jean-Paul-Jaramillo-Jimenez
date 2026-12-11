"""Ordenamiento topológico y análisis de cardinalidad sobre el esquema relacional."""

from collections import deque
from typing import Any, Dict, List, Set


def orden_topologico_tablas(esquema: Dict[str, Any]) -> List[str]:
    """
    Calcula el orden de inserción seguro (tablas padre antes que tablas hijo)
    mediante el algoritmo de Kahn a partir de las relaciones de llave foránea.
    """
    tablas = list(esquema.get("tablas", {}).keys())
    if not tablas:
        return []

    hijos_de: Dict[str, Set[str]] = {t: set() for t in tablas}
    grado_entrada: Dict[str, int] = {t: 0 for t in tablas}

    for rel in esquema.get("relaciones", []):
        hija = rel.get("desde_tabla")
        padre = rel.get("hacia_tabla")
        if not hija or not padre or hija == padre:
            continue
        if hija in grado_entrada and padre in hijos_de and hija not in hijos_de[padre]:
            hijos_de[padre].add(hija)
            grado_entrada[hija] += 1

    cola = deque(sorted(t for t, deg in grado_entrada.items() if deg == 0))
    orden: List[str] = []

    while cola:
        actual = cola.popleft()
        orden.append(actual)
        for hija in sorted(hijos_de[actual]):
            grado_entrada[hija] -= 1
            if grado_entrada[hija] == 0:
                cola.append(hija)

    # Si existe un ciclo de dependencias mutuas, agrega las tablas restantes al final
    if len(orden) < len(tablas):
        faltantes = sorted(t for t in tablas if t not in orden)
        orden.extend(faltantes)

    return orden


def analizar_cardinalidad(esquema: Dict[str, Any]) -> Dict[str, Any]:
    """
    Identifica posibles tablas puente (N:M) y relaciones 1:N para orientar
    el diseño documental (MongoDB) y de grafos (Neo4j).
    """
    tablas_puente: List[str] = []
    relaciones_1_n: List[Dict[str, str]] = []

    fks_por_tabla: Dict[str, List[Dict[str, str]]] = {}
    for rel in esquema.get("relaciones", []):
        fks_por_tabla.setdefault(rel["desde_tabla"], []).append(rel)

    for tabla, info in esquema.get("tablas", {}).items():
        fks = fks_por_tabla.get(tabla, [])
        cols = info.get("columnas", [])
        pk = set(info.get("pk", []))
        fk_cols = {r["desde_columna"] for r in fks}

        # Heurística clásica de tabla puente N:M: >= 2 FKs y pocas columnas propias o PK compuesta por FKs
        es_puente = len(fks) >= 2 and (
            (pk and pk.issubset(fk_cols)) or len(cols) <= len(fk_cols) + 2
        )
        if es_puente:
            tablas_puente.append(tabla)
        else:
            for r in fks:
                relaciones_1_n.append(
                    {
                        "padre": r["hacia_tabla"],
                        "hijo": r["desde_tabla"],
                        "columna_fk": r["desde_columna"],
                    }
                )

    return {
        "orden_topologico": orden_topologico_tablas(esquema),
        "tablas_puente_nm": tablas_puente,
        "relaciones_1_n": relaciones_1_n,
    }
