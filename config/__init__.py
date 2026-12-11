"""Configuración centralizada y patrones ponderados de detección SQL."""

from .settings import (
    CASSANDRA_CONTAINER,
    CASSANDRA_KEYSPACE,
    Dialecto,
    GEMINI_API_KEY,
    MODELO_GEMINI,
    MONGO_DB,
    MONGO_URI,
    NEO4J_AUTH,
    NEO4J_URI,
    PATRONES_MYSQL,
    PATRONES_POSTGRES,
    RANGO_REGISTROS_MAX,
    RANGO_REGISTROS_MIN,
    SQL_CONFIG,
)

__all__ = [
    "CASSANDRA_CONTAINER",
    "CASSANDRA_KEYSPACE",
    "Dialecto",
    "GEMINI_API_KEY",
    "MODELO_GEMINI",
    "MONGO_DB",
    "MONGO_URI",
    "NEO4J_AUTH",
    "NEO4J_URI",
    "PATRONES_MYSQL",
    "PATRONES_POSTGRES",
    "RANGO_REGISTROS_MAX",
    "RANGO_REGISTROS_MIN",
    "SQL_CONFIG",
]
