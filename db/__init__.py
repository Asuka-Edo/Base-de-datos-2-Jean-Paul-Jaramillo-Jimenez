"""Capa de acceso a datos para motores SQL (Docker) y NoSQL (MongoDB, Cassandra, Neo4j)."""

from .nosql_connections import (
    ejecutar_cql_docker,
    ejecutar_plan_cassandra,
    ejecutar_plan_mongodb,
    ejecutar_plan_neo4j,
    verificar_conexion_cassandra,
    verificar_conexion_mongo,
    verificar_conexion_neo4j,
)
from .sql_connections import (
    conectar_sql,
    contar_registros_por_tabla,
    ejecutar_consultas_sql,
    ejecutar_inserts,
    inspeccionar_esquema,
    leer_datos_tablas,
    limpiar_sandbox_sql,
    materializar_ddl_y_rutinas,
    validar_en_docker,
    verificar_conexion_sql,
)

__all__ = [
    "conectar_sql",
    "contar_registros_por_tabla",
    "ejecutar_consultas_sql",
    "ejecutar_cql_docker",
    "ejecutar_inserts",
    "ejecutar_plan_cassandra",
    "ejecutar_plan_mongodb",
    "ejecutar_plan_neo4j",
    "inspeccionar_esquema",
    "leer_datos_tablas",
    "limpiar_sandbox_sql",
    "materializar_ddl_y_rutinas",
    "validar_en_docker",
    "verificar_conexion_cassandra",
    "verificar_conexion_mongo",
    "verificar_conexion_neo4j",
    "verificar_conexion_sql",
]
