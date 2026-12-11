"""Configuración de conexiones a motores SQL/NoSQL, Gemini y patrones de dialecto."""

import os
from pathlib import Path
from typing import Dict, List, Literal, Tuple

_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def _cargar_env_respaldo(ruta: Path) -> None:
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        clave = clave.strip()
        valor = valor.strip().strip('"').strip("'")
        if clave and clave not in os.environ:
            os.environ[clave] = valor


try:
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=_ENV_PATH)
except ImportError:
    _cargar_env_respaldo(_ENV_PATH)

Dialecto = Literal["mysql", "postgres"]

MODELO_GEMINI: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

RANGO_REGISTROS_MIN: int = 1
RANGO_REGISTROS_MAX: int = 50

SQL_CONFIG: Dict[str, Dict[str, object]] = {
    "postgres": {
        "host": os.getenv("PG_HOST", "127.0.0.1"),
        "port": int(os.getenv("PG_PORT", "5434")),
        "user": os.getenv("PG_USER", "admin"),
        "password": os.getenv("PG_PASSWORD", "secret"),
        "dbname": os.getenv("PG_DB", "sandbox"),
    },
    "mysql": {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3307")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", "secret"),
        "database": os.getenv("MYSQL_DB", "sandbox"),
    },
}

MONGO_URI: str = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017/")
MONGO_DB: str = os.getenv("MONGO_DB", "migracion_poliglota")

CASSANDRA_CONTAINER: str = os.getenv("CASSANDRA_CONTAINER", "cassandra_destino")
CASSANDRA_KEYSPACE: str = os.getenv("CASSANDRA_KEYSPACE", "migracion_poliglota")

NEO4J_URI: str = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
NEO4J_AUTH: Tuple[str, str] = (
    os.getenv("NEO4J_USER", "neo4j"),
    os.getenv("NEO4J_PASSWORD", "secret123"),
)

# Patrones estrictos ponderados: (regex, peso, etiqueta)
PATRONES_MYSQL: List[Tuple[str, int, str]] = [
    (r"`[a-zA-Z_][a-zA-Z0-9_$]*`", 5, "identificador con backticks"),
    (r"\bAUTO_INCREMENT\b", 5, "AUTO_INCREMENT"),
    (r"\bENGINE\s*=\s*(?:InnoDB|MyISAM|MEMORY)\b", 5, "ENGINE=..."),
    (r"\b(?:DEFAULT\s+)?(?:CHARACTER\s+SET|CHARSET)\s*=\s*\w+", 5, "DEFAULT CHARSET"),
    (r"\bON\s+DUPLICATE\s+KEY\s+UPDATE\b", 5, "ON DUPLICATE KEY UPDATE"),
    (r"\bDELIMITER\s+\S+", 5, "DELIMITER (procedimientos)"),
    (r"\bSHOW\s+(?:TABLES|DATABASES|COLUMNS|CREATE\s+TABLE)\b", 5, "SHOW ..."),
    (r"\bUNSIGNED\b", 5, "UNSIGNED"),
    (r"\b(?:TINYINT|MEDIUMINT|MEDIUMTEXT|LONGTEXT)\b", 3, "tipos MySQL"),
    (r"\b(?:IFNULL|GROUP_CONCAT|DATE_FORMAT|LAST_INSERT_ID)\s*\(", 3, "funciones MySQL"),
    (r"\bLIMIT\s+\d+\s*,\s*\d+\b", 3, "LIMIT offset, count"),
    (r"\bDATETIME(?:\s*\(\d+\))?\b", 1, "DATETIME"),
    (r"\bUSE\s+[`'\"]?[a-zA-Z_]\w*[`'\"]?\s*;", 1, "USE db;"),
]

PATRONES_POSTGRES: List[Tuple[str, int, str]] = [
    (r"\b(?:SMALLSERIAL|SERIAL|BIGSERIAL)\b", 5, "SERIAL / BIGSERIAL"),
    (r"::[a-zA-Z_][a-zA-Z0-9_\[\]]*", 5, "cast ::tipo"),
    (r"\bILIKE\b", 5, "ILIKE"),
    (r"\bON\s+CONFLICT\b", 5, "ON CONFLICT"),
    (r"\bCREATE\s+EXTENSION\b", 5, "CREATE EXTENSION"),
    (r"\$[a-zA-Z_]*\$.*?\$[a-zA-Z_]*\$", 5, "bloque dollar-quoted $$...$$"),
    (r"\bLANGUAGE\s+plpgsql\b", 5, "LANGUAGE plpgsql"),
    (r"\b(?:JSONB|BYTEA|TIMESTAMPTZ|UUID)\b", 5, "tipos nativos Postgres"),
    (r"\bRETURNING\s+(?:\*|[a-zA-Z_]\w*)", 3, "RETURNING"),
    (r"\b(?:STRING_AGG|ARRAY_AGG|DATE_TRUNC)\s*\(", 3, "funciones Postgres"),
    (r"\b(?:VARCHAR\s*\(\d+\)|TEXT|INT(?:EGER)?)\s*\[\s*\]", 3, "arrays tipo[]"),
    (r"\bGENERATED\s+(?:ALWAYS|BY\s+DEFAULT)\s+AS\s+IDENTITY\b", 1, "GENERATED AS IDENTITY"),
]
