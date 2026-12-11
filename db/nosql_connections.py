"""Capa de conexión y ejecución para MongoDB, Apache Cassandra (Docker cqlsh) y Neo4j."""

import json
import subprocess
from typing import Any, Dict, List, Tuple

from config.settings import (
    CASSANDRA_CONTAINER,
    CASSANDRA_KEYSPACE,
    MONGO_DB,
    MONGO_URI,
    NEO4J_AUTH,
    NEO4J_URI,
)


def verificar_conexion_mongo() -> Tuple[bool, str]:
    try:
        from pymongo import MongoClient

        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
        client.admin.command("ping")
        client.close()
        return True, "MongoDB conectado correctamente."
    except Exception as exc:
        return False, f"MongoDB sin conexión: {exc}"


def verificar_conexion_cassandra() -> Tuple[bool, str]:
    try:
        res = subprocess.run(
            ["docker", "exec", CASSANDRA_CONTAINER, "cqlsh", "-e", "DESCRIBE KEYSPACES"],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=10,
        )
        if res.returncode == 0:
            return True, "Apache Cassandra (cqlsh Docker) conectado correctamente."
        return False, f"Cassandra error: {res.stderr.strip() or res.stdout.strip()}"
    except Exception as exc:
        return False, f"Cassandra sin conexión: {exc}"


def verificar_conexion_neo4j() -> Tuple[bool, str]:
    try:
        from neo4j import GraphDatabase

        driver = GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH)
        driver.verify_connectivity()
        driver.close()
        return True, "Neo4j conectado correctamente."
    except Exception as exc:
        return False, f"Neo4j sin conexión: {exc}"


def ejecutar_plan_mongodb(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Materializa colecciones e índices/documentos en MongoDB y ejecuta pipelines equivalentes."""
    try:
        from pymongo import MongoClient
    except ImportError as exc:
        raise RuntimeError("Falta 'pymongo'. Ejecuta: pip install -r requirements.txt") from exc

    mongo_client = MongoClient(MONGO_URI)
    try:
        db = mongo_client[MONGO_DB]
        resumen_cols: Dict[str, int] = {}
        colecciones_dict = plan.get("colecciones", {})
        if not isinstance(colecciones_dict, dict) or not colecciones_dict:
            raise ValueError("El plan de MongoDB no contiene colecciones válidas.")

        for nombre_col, docs in colecciones_dict.items():
            col = db[nombre_col]
            col.drop()
            if docs:
                col.insert_many(docs)
            resumen_cols[nombre_col] = len(docs)

        resultados_consultas: List[Dict[str, Any]] = []
        for item in plan.get("consultas_equivalentes", []):
            col_name = item["coleccion"]
            pipeline = item.get("pipeline", [])
            cmd_texto = f"db.{col_name}.aggregate({json.dumps(pipeline, ensure_ascii=False)})"
            try:
                docs_res = list(db[col_name].aggregate(pipeline))
                docs_res = json.loads(json.dumps(docs_res, default=str))
                resultados_consultas.append(
                    {
                        "sql_original": item.get("sql_original", ""),
                        "consulta_mongo": cmd_texto,
                        "resultados": docs_res,
                    }
                )
            except Exception as exc:
                resultados_consultas.append(
                    {
                        "sql_original": item.get("sql_original", ""),
                        "consulta_mongo": cmd_texto,
                        "error": str(exc),
                        "resultados": [],
                    }
                )

        return {
            "justificacion": plan.get("justificacion_modelado", ""),
            "colecciones": resumen_cols,
            "consultas": resultados_consultas,
        }
    finally:
        mongo_client.close()


def ejecutar_cql_docker(script_cql: str) -> str:
    """Ejecuta sentencias CQL mediante docker exec cqlsh con UTF-8 explícito en Windows."""
    res = subprocess.run(
        ["docker", "exec", "-i", CASSANDRA_CONTAINER, "cqlsh"],
        input=script_cql,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip() or "Error desconocido en cqlsh.")
    return res.stdout.strip()


def ejecutar_plan_cassandra(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Crea KEYSPACE/tablas CQL, inserta datos y ejecuta las consultas CQL equivalentes."""
    tablas = plan.get("create_tables", [])
    inserts = plan.get("inserts", [])
    if not tablas:
        raise ValueError("El plan de Cassandra no definió sentencias CREATE TABLE.")

    script_carga = (
        f"DROP KEYSPACE IF EXISTS {CASSANDRA_KEYSPACE};\n"
        f"CREATE KEYSPACE {CASSANDRA_KEYSPACE} "
        "WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};\n"
        f"USE {CASSANDRA_KEYSPACE};\n"
        + "\n".join(tablas)
        + "\n"
        + "\n".join(inserts)
        + "\n"
    )
    ejecutar_cql_docker(script_carga)

    resultados_cql: List[Dict[str, Any]] = []
    for item in plan.get("consultas_cql", []):
        cql_q = item["cql"]
        try:
            salida = ejecutar_cql_docker(f"USE {CASSANDRA_KEYSPACE};\n{cql_q}\n")
            resultados_cql.append(
                {
                    "sql_original": item.get("sql_original", ""),
                    "cql": cql_q,
                    "salida_cqlsh": salida,
                }
            )
        except Exception as exc:
            resultados_cql.append(
                {
                    "sql_original": item.get("sql_original", ""),
                    "cql": cql_q,
                    "error": str(exc),
                }
            )

    return {
        "justificacion": plan.get("justificacion_modelado", ""),
        "tablas": tablas,
        "consultas": resultados_cql,
    }


def ejecutar_plan_neo4j(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Crea nodos y relaciones en Neo4j y ejecuta las consultas Cypher equivalentes."""
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise RuntimeError("Falta 'neo4j'. Ejecuta: pip install -r requirements.txt") from exc

    nodos = plan.get("nodos", [])
    relaciones = plan.get("relaciones", [])
    if not nodos:
        raise ValueError("El plan de Neo4j no contiene sentencias CREATE de nodos.")

    driver = GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH)
    try:
        with driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
            for stmt in nodos:
                session.run(stmt)
            for stmt in relaciones:
                session.run(stmt)

            resultados_cypher: List[Dict[str, Any]] = []
            for item in plan.get("consultas_cypher", []):
                cypher_q = item["cypher"]
                try:
                    records = [r.data() for r in session.run(cypher_q)]
                    records = json.loads(json.dumps(records, default=str))
                    resultados_cypher.append(
                        {
                            "sql_original": item.get("sql_original", ""),
                            "cypher": cypher_q,
                            "resultados": records,
                        }
                    )
                except Exception as exc:
                    resultados_cypher.append(
                        {
                            "sql_original": item.get("sql_original", ""),
                            "cypher": cypher_q,
                            "error": str(exc),
                            "resultados": [],
                        }
                    )

        return {
            "justificacion": plan.get("justificacion_modelado", ""),
            "nodos": len(nodos),
            "relaciones": len(relaciones),
            "consultas": resultados_cypher,
        }
    finally:
        driver.close()
