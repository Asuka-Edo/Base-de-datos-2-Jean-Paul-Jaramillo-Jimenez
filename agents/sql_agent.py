"""Agentes SQL: Fase 1 (autocorrección sintáctica/Docker) y Fase 3 (poblado sintético)."""

import json
from typing import Any, Callable, Dict, List

from config.settings import Dialecto
from core.sql_analyzer import dividir_sentencias_sql, validar_sintaxis_estatica
from core.topology import orden_topologico_tablas
from db.sql_connections import (
    contar_registros_por_tabla,
    ejecutar_inserts,
    leer_datos_tablas,
    validar_en_docker,
)
from .gemini_client import generar_texto_gemini, limpiar_bloques_codigo

LogFn = Callable[[str], None]


def agente_revisar_y_corregir(
    client: Any,
    sql_original: str,
    dialecto: Dialecto,
    log: LogFn,
    max_reintentos: int = 4,
) -> str:
    """
    Fase 1: Valida sintaxis con sqlglot y prueba ejecución real en Docker (con ROLLBACK).
    Si existen errores, solicita a Gemini corregir el script en un ciclo iterativo.
    """
    ok_est, err_est = validar_sintaxis_estatica(sql_original, dialecto)
    if ok_est:
        ok_doc, err_doc = validar_en_docker(sql_original, dialecto)
        if ok_doc:
            log(f"[Fase 1] Script válido en sintaxis y verificado en {dialecto.upper()} Docker (ROLLBACK limpio).")
            return sql_original.strip()
        error_inicial = err_doc or "Error desconocido en Docker."
    else:
        error_inicial = err_est or "Error de sintaxis."

    log(f"[Fase 1] Error detectado: {error_inicial}")
    log("[Fase 1] Enviando script y diagnóstico al Agente Corrector Gemini...")

    sql_actual = sql_original
    ultimo_error = error_inicial

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un DBA experto en {dialecto.upper()}.
Corrige el siguiente script SQL (tablas, llaves primarias/foráneas, restricciones, procedimientos almacenados y consultas) para que ejecute sin errores en {dialecto.upper()}.
REGLAS:
1. Conserva la intención, nombres de tablas, relaciones y lógica original del script.
2. Si es MySQL con procedimientos/triggers, usa DELIMITER // antes del CREATE PROCEDURE/TRIGGER y DELIMITER ; al final.
3. Si es PostgreSQL con procedimientos/funciones, usa bloques $$ ... $$ y LANGUAGE plpgsql.
4. Devuelve ÚNICAMENTE el código SQL corregido, sin explicaciones ni texto fuera del código.

Error reportado por el validador:
{ultimo_error}

Script SQL:
```sql
{sql_actual}
```"""
        candidato = limpiar_bloques_codigo(generar_texto_gemini(client, prompt))

        ok_sin, err_sin = validar_sintaxis_estatica(candidato, dialecto)
        if not ok_sin:
            sql_actual = candidato
            ultimo_error = err_sin or "Error de sintaxis tras corrección."
            log(f"  [Reintento {intento}/{max_reintentos}] Falló sintaxis estática: {ultimo_error}")
            continue

        ok_doc, err_doc = validar_en_docker(candidato, dialecto)
        if ok_doc:
            log(f"[Fase 1] Script corregido y verificado en {dialecto.upper()} Docker (intento {intento}).")
            return candidato

        sql_actual = candidato
        ultimo_error = err_doc or "Error al ejecutar en Docker."
        log(f"  [Reintento {intento}/{max_reintentos}] Falló en Docker: {ultimo_error}")

    raise RuntimeError(f"No se pudo corregir el script tras {max_reintentos} intentos: {ultimo_error}")


def agente_poblar_sql(
    client: Any,
    esquema: Dict[str, Any],
    dialecto: Dialecto,
    registros_por_tabla: int,
    log: LogFn,
    max_reintentos: int = 4,
) -> Dict[str, Any]:
    """
    Fase 3: Genera e inserta exactamente `registros_por_tabla` registros por tabla,
    respetando el orden topológico y corrigiendo violaciones de restricciones.
    """
    tablas = list(esquema.get("tablas", {}).keys())
    if not tablas:
        raise RuntimeError("No se encontraron tablas materializadas en el esquema.")

    orden = orden_topologico_tablas(esquema)
    conteos_previos = contar_registros_por_tabla(tablas, dialecto)
    faltantes = {t: max(0, registros_por_tabla - conteos_previos.get(t, 0)) for t in orden}

    if all(v == 0 for v in faltantes.values()):
        log("[Fase 3] Las tablas ya contienen al menos la cantidad solicitada de registros.")
        return {
            "orden_topologico": orden,
            "conteos": conteos_previos,
            "datos": leer_datos_tablas(tablas, dialecto),
        }

    log(f"[Fase 3] Orden topológico calculado: {' -> '.join(orden)}")
    ultimo_error = ""
    conteos_finales: Dict[str, int] = {}

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un ingeniero de datos experto en {dialecto.upper()}.
Genera sentencias INSERT válidas para poblar las tablas en el orden topológico exacto: {json.dumps(orden, ensure_ascii=False)}.

OBJETIVO DE VOLUMEN EXACTO:
- Cada tabla debe quedar con EXACTAMENTE {registros_por_tabla} registros en total.
- Registros ya existentes por tabla antes de tus INSERT: {json.dumps(conteos_previos, ensure_ascii=False)}.
- Cantidad exacta de INSERTs nuevos a generar por tabla: {json.dumps(faltantes, ensure_ascii=False)}.

REGLAS ESTRICTAS:
1. Respeta el orden topológico (tablas padre antes que tablas hijo).
2. Cumple todas las restricciones PRIMARY KEY, FOREIGN KEY, NOT NULL, UNIQUE y CHECK.
3. Si las PK son enteras/SERIAL/AUTO_INCREMENT, usa IDs explícitos consecutivos (p. ej. 1..{registros_por_tabla}) o valores coherentes para garantizar que las FK apunten a padres existentes.
4. Si una columna es UNIQUE, genera valores distintos en cada fila.
5. Si existen auto-referencias o ciclos, inserta primero con FK NULL (si es nullable) o apunta a un ID ya insertado en la misma tabla.
6. Devuelve ÚNICAMENTE las sentencias INSERT en SQL válido para {dialecto.upper()}, sin explicaciones.

Esquema completo (tablas, columnas, tipos, PK, FK, restricciones):
{json.dumps(esquema, indent=2, ensure_ascii=False)}

{f"Error en el intento anterior (corrígelo manteniendo el conteo exacto): {ultimo_error}" if ultimo_error else ""}
"""
        sql_inserts = limpiar_bloques_codigo(generar_texto_gemini(client, prompt))
        sentencias = dividir_sentencias_sql(sql_inserts, dialecto)
        if not sentencias:
            ultimo_error = "El agente no devolvió sentencias INSERT."
            log(f"  [Poblador Reintento {intento}/{max_reintentos}] {ultimo_error}")
            continue

        try:
            conteos_finales = ejecutar_inserts(
                sentencias,
                dialecto,
                tablas_verificar=orden,
                cantidad_esperada=registros_por_tabla,
            )
            log(
                f"[Fase 3] Poblado exitoso en {dialecto.upper()} (intento {intento}): "
                f"{conteos_finales}"
            )
            break
        except Exception as exc:
            ultimo_error = str(exc)
            log(f"  [Poblador Reintento {intento}/{max_reintentos}] Error/Integridad: {ultimo_error}")
            if intento == max_reintentos:
                raise RuntimeError(
                    f"No se pudo poblar correctamente tras {max_reintentos} intentos: {ultimo_error}"
                ) from exc

    datos = leer_datos_tablas(orden, dialecto)
    return {
        "orden_topologico": orden,
        "conteos": conteos_finales,
        "datos": datos,
    }
