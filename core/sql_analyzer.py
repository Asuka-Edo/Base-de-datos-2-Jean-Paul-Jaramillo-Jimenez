"""Análisis léxico, detección ponderada de dialecto, división de sentencias y validación sqlglot."""

import re
from typing import Any, Dict, List, Optional, Tuple

try:
    import sqlglot
    from sqlglot.errors import ParseError
except ImportError:  # pragma: no cover - permite ejecutar pruebas básicas sin sqlglot instalado
    sqlglot = None  # type: ignore

    class ParseError(Exception):
        pass


from config.settings import Dialecto, PATRONES_MYSQL, PATRONES_POSTGRES


def limpiar_sql_para_deteccion(sql: str) -> str:
    """Elimina comentarios y literales de texto antes de evaluar patrones de dialecto."""
    limpio = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    limpio = re.sub(r"(?:--|#)[^\n]*", " ", limpio)
    # Conserva bloques dollar-quoted ($$...$$) fuera de literales simples para detectar PL/pgSQL
    limpio = re.sub(r"'(?:\\'|''|[^'])*'", "''", limpio)
    return limpio


def dividir_sentencias_sql(sql: str, dialecto: Dialecto) -> List[str]:
    """
    Divide sentencias SQL respetando bloques de procedimientos almacenados:
    - En MySQL: respeta directivas DELIMITER // ... //
    - En PostgreSQL: respeta comillas simples y bloques dollar-quoted $tag$ ... $tag$
    """
    if dialecto == "mysql":
        return _dividir_sentencias_mysql(sql)
    return _dividir_sentencias_postgres(sql)


def _dividir_sentencias_mysql(sql: str) -> List[str]:
    sentencias: List[str] = []
    delimitador = ";"
    buffer: List[str] = []

    for linea in sql.splitlines():
        m = re.match(r"^\s*DELIMITER\s+(\S+)\s*$", linea, re.IGNORECASE)
        if m:
            pendiente = "\n".join(buffer).strip()
            if pendiente:
                sentencias.extend(_separar_por_delimitador(pendiente, delimitador))
                buffer = []
            delimitador = m.group(1)
            continue

        buffer.append(linea)
        acumulado = "\n".join(buffer).strip()
        if acumulado.endswith(delimitador):
            stmt = acumulado[: -len(delimitador)].strip()
            if stmt:
                if delimitador == ";":
                    sentencias.extend(_separar_por_delimitador(stmt + ";", ";"))
                else:
                    sentencias.append(stmt)
            buffer = []

    resto = "\n".join(buffer).strip()
    if resto:
        sentencias.extend(_separar_por_delimitador(resto, delimitador))
    return [s for s in sentencias if s.strip()]


def _separar_por_delimitador(bloque: str, delimitador: str) -> List[str]:
    if delimitador != ";":
        partes = [p.strip() for p in bloque.split(delimitador) if p.strip()]
        return partes

    sentencias: List[str] = []
    actual: List[str] = []
    i, n = 0, len(bloque)
    en_comilla_simple = False
    en_backtick = False

    while i < n:
        ch = bloque[i]
        if not en_comilla_simple and not en_backtick:
            if bloque[i : i + 2] == "--" or ch == "#":
                fin = bloque.find("\n", i)
                i = n if fin == -1 else fin + 1
                continue
            if bloque[i : i + 2] == "/*":
                fin = bloque.find("*/", i + 2)
                i = n if fin == -1 else fin + 2
                continue

        if not en_backtick and ch == "'":
            if en_comilla_simple and i + 1 < n and bloque[i + 1] == "'":
                actual.append("''")
                i += 2
                continue
            if en_comilla_simple and i > 0 and bloque[i - 1] == "\\":
                actual.append(ch)
                i += 1
                continue
            en_comilla_simple = not en_comilla_simple
            actual.append(ch)
            i += 1
            continue

        if not en_comilla_simple and ch == "`":
            en_backtick = not en_backtick
            actual.append(ch)
            i += 1
            continue

        if not en_comilla_simple and not en_backtick and ch == ";":
            stmt = "".join(actual).strip()
            if stmt:
                sentencias.append(stmt)
            actual = []
            i += 1
            continue

        actual.append(ch)
        i += 1

    resto = "".join(actual).strip()
    if resto:
        sentencias.append(resto)
    return sentencias


def _dividir_sentencias_postgres(sql: str) -> List[str]:
    sentencias: List[str] = []
    actual: List[str] = []
    i, n = 0, len(sql)
    en_comilla_simple = False
    tag_dolar: Optional[str] = None

    while i < n:
        ch = sql[i]

        if not en_comilla_simple and not tag_dolar and sql[i : i + 2] == "--":
            fin = sql.find("\n", i)
            i = n if fin == -1 else fin + 1
            continue

        if not en_comilla_simple and not tag_dolar and sql[i : i + 2] == "/*":
            fin = sql.find("*/", i + 2)
            i = n if fin == -1 else fin + 2
            continue

        if not tag_dolar and ch == "'":
            if en_comilla_simple and i + 1 < n and sql[i + 1] == "'":
                actual.append("''")
                i += 2
                continue
            en_comilla_simple = not en_comilla_simple
            actual.append(ch)
            i += 1
            continue

        if not en_comilla_simple and ch == "$":
            m = re.match(r"\$[a-zA-Z_]*\$", sql[i:])
            if m:
                etiqueta = m.group(0)
                if tag_dolar is None:
                    tag_dolar = etiqueta
                elif tag_dolar == etiqueta:
                    tag_dolar = None
                actual.append(etiqueta)
                i += len(etiqueta)
                continue

        if not en_comilla_simple and not tag_dolar and ch == ";":
            stmt = "".join(actual).strip()
            if stmt:
                sentencias.append(stmt)
            actual = []
            i += 1
            continue

        actual.append(ch)
        i += 1

    resto = "".join(actual).strip()
    if resto:
        sentencias.append(resto)
    return sentencias


def es_procedimiento_o_funcion(stmt: str) -> bool:
    return bool(
        re.match(
            r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:PROCEDURE|FUNCTION|TRIGGER)\b",
            stmt,
            re.IGNORECASE,
        )
    )


def es_consulta_o_llamada(stmt: str) -> bool:
    return bool(re.match(r"^\s*(?:SELECT|WITH|CALL|SHOW)\b", stmt, re.IGNORECASE))


def validar_sintaxis_estatica(sql: str, dialecto: Dialecto) -> Tuple[bool, Optional[str]]:
    """Valida sintaxis estática con sqlglot (rutinas almacenadas se validan en Docker)."""
    sentencias = dividir_sentencias_sql(sql, dialecto)
    if not sentencias:
        return False, "El script está vacío o no contiene sentencias SQL."

    if sqlglot is None:
        return False, "Falta la librería 'sqlglot'. Instala las dependencias con pip install -r requirements.txt."

    for stmt in sentencias:
        if es_procedimiento_o_funcion(stmt):
            continue
        try:
            parsed = sqlglot.parse(stmt, read=dialecto)
            if not parsed or all(p is None for p in parsed):
                return False, f"[Sintaxis] Sentencia no reconocida: {stmt[:80]}"
        except ParseError as exc:
            return False, f"[Sintaxis] {exc}"
    return True, None


def detectar_dialecto(sql: str) -> Tuple[Dialecto, Dict[str, Any]]:
    """
    Detecta el dialecto (MySQL o PostgreSQL) limpiando comentarios y literales
    y evaluando patrones léxicos ponderados + parseo exclusivo con sqlglot.
    """
    limpio = limpiar_sql_para_deteccion(sql)
    p_mysql, p_pg = 0, 0
    h_mysql: List[str] = []
    h_pg: List[str] = []

    for patron, peso, etq in PATRONES_MYSQL:
        if re.search(patron, limpio, re.IGNORECASE | re.DOTALL):
            p_mysql += peso
            h_mysql.append(f"{etq} (+{peso})")

    for patron, peso, etq in PATRONES_POSTGRES:
        if re.search(patron, limpio, re.IGNORECASE | re.DOTALL):
            p_pg += peso
            h_pg.append(f"{etq} (+{peso})")

    val_my, _ = validar_sintaxis_estatica(sql, "mysql")
    val_pg, _ = validar_sintaxis_estatica(sql, "postgres")

    if val_my and not val_pg:
        p_mysql += 4
        h_mysql.append("parseo exclusivo sqlglot (+4)")
    elif val_pg and not val_my:
        p_pg += 4
        h_pg.append("parseo exclusivo sqlglot (+4)")

    dialecto: Dialecto = "postgres" if p_pg > p_mysql else "mysql"
    return dialecto, {
        "dialecto": dialecto,
        "puntos_mysql": p_mysql,
        "puntos_postgres": p_pg,
        "hallazgos_mysql": h_mysql,
        "hallazgos_postgres": h_pg,
        "valido_estatico_mysql": val_my,
        "valido_estatico_postgres": val_pg,
    }


def formatear_sql(sql: str, origen: Dialecto, destino: Optional[Dialecto] = None) -> str:
    """Formatea o transpila sentencias SQL usando sqlglot conservando rutinas si aplica."""
    if sqlglot is None:
        return sql.strip()

    destino_final = destino or origen
    sentencias = dividir_sentencias_sql(sql, origen)
    salida: List[str] = []

    for stmt in sentencias:
        if es_procedimiento_o_funcion(stmt):
            salida.append(stmt.strip() + ("" if stmt.strip().endswith(";") else ";"))
            continue
        try:
            transpiladas = sqlglot.transpile(
                stmt,
                read=origen,
                write=destino_final,
                pretty=True,
            )
            for t in transpiladas:
                if t.strip():
                    salida.append(t.strip() + ";")
        except ParseError:
            salida.append(stmt.strip() + ("" if stmt.strip().endswith(";") else ";"))

    return "\n\n".join(salida)
