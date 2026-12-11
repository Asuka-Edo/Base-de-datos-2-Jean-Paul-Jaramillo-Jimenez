"""Agentes de migración NoSQL: Fase 4 (MongoDB), Fase 5 (Cassandra) y Fase 6 (Neo4j)."""

import json
from typing import Any, Callable, Dict, List

from core.topology import analizar_cardinalidad
from db.nosql_connections import (
    ejecutar_plan_cassandra,
    ejecutar_plan_mongodb,
    ejecutar_plan_neo4j,
)
from .gemini_client import generar_json_gemini

LogFn = Callable[[str], None]


def agente_migrar_y_consultar_mongodb(
    client: Any,
    esquema: Dict[str, Any],
    datos_sql: Dict[str, List[Dict[str, Any]]],
    consultas_sql: List[str],
    log: LogFn,
    max_reintentos: int = 3,
) -> Dict[str, Any]:
    """Fase 4: Diseña colecciones embebidas/referenciadas en MongoDB y ejecuta consultas equivalentes."""
    cardinalidad = analizar_cardinalidad(esquema)
    ultimo_error = ""

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un arquitecto experto en MongoDB.
1. Analiza el esquema relacional y las relaciones detectadas:
   - Embebe como arreglos de subdocumentos las relaciones 1:N fuertes (ej. líneas de pedido dentro de pedido, o hijos dependientes).
   - Referencia por ID las entidades independientes o relaciones N:M (tablas puente: {json.dumps(cardinalidad['tablas_puente_nm'], ensure_ascii=False)}).
2. Usa todos los datos reales entregados en 'Datos SQL' sin omitir registros.
3. Traduce cada una de las consultas SQL dadas a su consulta equivalente en MongoDB usando una colección y un pipeline de agregación JSON válido.

Devuelve ÚNICAMENTE un JSON con esta estructura exacta:
{{
  "justificacion_modelado": "Explicación clara de qué entidades se embebieron, cuáles se referenciaron y por qué",
  "colecciones": {{
    "nombre_coleccion": [ {{ "_id": 1, "...": "..." }} ]
  }},
  "consultas_equivalentes": [
    {{
      "sql_original": "...",
      "coleccion": "nombre_coleccion",
      "pipeline": [ {{ "$match": {{}} }}, {{ "$limit": 5 }} ]
    }}
  ]
}}

Esquema SQL:
{json.dumps(esquema, indent=2, ensure_ascii=False)}

Análisis de cardinalidad:
{json.dumps(cardinalidad, indent=2, ensure_ascii=False)}

Datos SQL:
{json.dumps(datos_sql, indent=2, ensure_ascii=False)}

Consultas SQL a traducir:
{json.dumps(consultas_sql, indent=2, ensure_ascii=False)}

{f"Error en el intento anterior (corrígelo): {ultimo_error}" if ultimo_error else ""}
"""
        try:
            plan = generar_json_gemini(client, prompt)
            res = ejecutar_plan_mongodb(plan)
            log(
                f"[Fase 4 - MongoDB] Creadas {len(res['colecciones'])} colecciones "
                f"y ejecutadas {len(res['consultas'])} consultas (intento {intento})."
            )
            return res
        except Exception as exc:
            ultimo_error = str(exc)
            log(f"  [MongoDB Reintento {intento}/{max_reintentos}] Error: {ultimo_error}")
            if intento == max_reintentos:
                raise RuntimeError(f"Error al migrar a MongoDB: {ultimo_error}") from exc

    return {}


def agente_migrar_y_consultar_cassandra(
    client: Any,
    esquema: Dict[str, Any],
    datos_sql: Dict[str, List[Dict[str, Any]]],
    consultas_sql: List[str],
    log: LogFn,
    max_reintentos: int = 3,
) -> Dict[str, Any]:
    """Fase 5: Diseña tablas CQL query-driven desnormalizadas, carga datos vía cqlsh y ejecuta consultas."""
    ultimo_error = ""

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un arquitecto experto en Apache Cassandra (CQL 3).
1. Diseña un modelo columnar desnormalizado orientado a consultas (query-driven, SIN JOINs ni FOREIGN KEYs).
2. Define tablas CQL con claves de partición (partition key) y columnas de agrupamiento (clustering columns) válidas que permitan responder las consultas dadas.
3. Usa únicamente tipos CQL válidos: int, bigint, text, decimal, double, boolean, timestamp, uuid, date.
4. Genera las sentencias INSERT CQL con todos los registros de 'Datos SQL' (escapa comillas simples duplicándolas '' dentro de strings).
5. Traduce cada consulta SQL dada a una sentencia SELECT válida en CQL sobre tus tablas (evita ALLOW FILTERING diseñando la clave de partición adecuada, o úsalo solo si no hay otra opción).

Devuelve ÚNICAMENTE un JSON con esta estructura exacta:
{{
  "justificacion_modelado": "Explicación de claves de partición, clustering columns y estrategia de desnormalización",
  "create_tables": ["CREATE TABLE IF NOT EXISTS ... (..., PRIMARY KEY (...));"],
  "inserts": ["INSERT INTO ... (...) VALUES (...);"],
  "consultas_cql": [
    {{
      "sql_original": "...",
      "cql": "SELECT * FROM ... LIMIT 5;"
    }}
  ]
}}

Esquema SQL:
{json.dumps(esquema, indent=2, ensure_ascii=False)}

Datos SQL:
{json.dumps(datos_sql, indent=2, ensure_ascii=False)}

Consultas SQL a traducir:
{json.dumps(consultas_sql, indent=2, ensure_ascii=False)}

{f"Error CQL anterior (corrígelo): {ultimo_error}" if ultimo_error else ""}
"""
        try:
            plan = generar_json_gemini(client, prompt)
            res = ejecutar_plan_cassandra(plan)
            log(
                f"[Fase 5 - Cassandra] Creadas {len(res['tablas'])} tablas CQL "
                f"y ejecutadas {len(res['consultas'])} consultas (intento {intento})."
            )
            return res
        except Exception as exc:
            ultimo_error = str(exc)
            log(f"  [Cassandra Reintento {intento}/{max_reintentos}] Error CQL: {ultimo_error}")
            if intento == max_reintentos:
                raise RuntimeError(f"Error al migrar a Cassandra: {ultimo_error}") from exc

    return {}


def agente_migrar_y_consultar_neo4j(
    client: Any,
    esquema: Dict[str, Any],
    datos_sql: Dict[str, List[Dict[str, Any]]],
    consultas_sql: List[str],
    log: LogFn,
    max_reintentos: int = 3,
) -> Dict[str, Any]:
    """Fase 6: Transforma entidades en nodos y FKs/tablas puente en relaciones Cypher en Neo4j."""
    cardinalidad = analizar_cardinalidad(esquema)
    ultimo_error = ""

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un arquitecto experto en Neo4j (Cypher).
1. Convierte cada fila de las entidades principales en nodos con etiqueta clara (:Entidad {{id: ..., ...}}).
2. Convierte cada llave foránea en una relación dirigida semántica [:VERBO_RELACION].
3. Si existen tablas puente N:M ({json.dumps(cardinalidad['tablas_puente_nm'], ensure_ascii=False)}), represéntalas preferiblemente como relaciones dirigidas con propiedades entre las entidades conectadas.
4. Traduce cada consulta SQL dada a su equivalente en Cypher (MATCH ... RETURN ...).

REGLAS ESTRICTAS:
- Cada elemento de 'nodos' y 'relaciones' debe ser una sola sentencia Cypher ejecutable SIN punto y coma final.
- Usa propiedades simples (int, float, string, boolean) y evita valores nulos dentro de llaves de búsqueda en MATCH.
- Devuelve ÚNICAMENTE un JSON con esta estructura exacta:
{{
  "justificacion_modelado": "Explicación de etiquetas de nodos, relaciones dirigidas y propiedades",
  "nodos": ["CREATE (:Cliente {{id: 1, nombre: 'Ana'}})", "..."],
  "relaciones": ["MATCH (a:Cliente {{id: 1}}), (b:Pedido {{id: 1}}) CREATE (a)-[:REALIZO]->(b)"],
  "consultas_cypher": [
    {{
      "sql_original": "...",
      "cypher": "MATCH (n) RETURN n LIMIT 5"
    }}
  ]
}}

Esquema SQL:
{json.dumps(esquema, indent=2, ensure_ascii=False)}

Análisis de cardinalidad:
{json.dumps(cardinalidad, indent=2, ensure_ascii=False)}

Datos SQL:
{json.dumps(datos_sql, indent=2, ensure_ascii=False)}

Consultas SQL a traducir:
{json.dumps(consultas_sql, indent=2, ensure_ascii=False)}

{f"Error Cypher anterior (corrígelo): {ultimo_error}" if ultimo_error else ""}
"""
        try:
            plan = generar_json_gemini(client, prompt)
            res = ejecutar_plan_neo4j(plan)
            log(
                f"[Fase 6 - Neo4j] Creados {res['nodos']} nodos, "
                f"{res['relaciones']} relaciones y {len(res['consultas'])} consultas Cypher (intento {intento})."
            )
            return res
        except Exception as exc:
            ultimo_error = str(exc)
            log(f"  [Neo4j Reintento {intento}/{max_reintentos}] Error Cypher: {ultimo_error}")
            if intento == max_reintentos:
                raise RuntimeError(f"Error al migrar a Neo4j: {ultimo_error}") from exc

    return {}
