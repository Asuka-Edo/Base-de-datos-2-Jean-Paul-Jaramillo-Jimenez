"""Capa de conexión, validación en Docker, inspección de catálogo y consultas SQL."""

import json
from typing import Any, Dict, List, Optional, Tuple

from config.settings import Dialecto, SQL_CONFIG
from core.sql_analyzer import dividir_sentencias_sql, es_consulta_o_llamada


def _citar_identificador(nombre: str, dialecto: Dialecto) -> str:
    if dialecto == "postgres":
        return '"' + nombre.replace('"', '""') + '"'
    return "`" + nombre.replace("`", "``") + "`"


def conectar_sql(dialecto: Dialecto, database_override: Optional[str] = None):
    """Abre una conexión real contra el contenedor PostgreSQL o MySQL."""
    cfg = dict(SQL_CONFIG[dialecto])
    if database_override:
        key = "dbname" if dialecto == "postgres" else "database"
        cfg[key] = database_override

    if dialecto == "postgres":
        try:
            import psycopg2
        except ImportError as exc:
            raise RuntimeError("Falta 'psycopg2-binary'. Ejecuta: pip install -r requirements.txt") from exc
        return psycopg2.connect(**cfg)

    try:
        import mysql.connector
    except ImportError as exc:
        raise RuntimeError("Falta 'mysql-connector-python'. Ejecuta: pip install -r requirements.txt") from exc
    return mysql.connector.connect(**cfg)


def verificar_conexion_sql(dialecto: Dialecto) -> Tuple[bool, str]:
    """Comprueba que el contenedor SQL acepte conexiones."""
    conn = None
    try:
        conn = conectar_sql(dialecto)
        cur = conn.cursor()
        cur.execute("SELECT 1;")
        cur.fetchall()
        cur.close()
        return True, f"{dialecto.upper()} conectado correctamente."
    except UnicodeDecodeError as exc:
        msg = exc.object.decode("cp1252", errors="replace").strip()
        return False, f"{dialecto.upper()} sin conexión: {msg}"
    except Exception as exc:
        return False, f"{dialecto.upper()} sin conexión: {exc}"
    finally:
        if conn is not None:
            conn.close()


def limpiar_sandbox_sql(dialecto: Dialecto) -> None:
    """Restaura un esquema/base sandbox limpia para materializar un nuevo script."""
    conn = conectar_sql(dialecto)
    try:
        conn.autocommit = True
        cur = conn.cursor()
        if dialecto == "postgres":
            cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        else:
            db = str(SQL_CONFIG["mysql"]["database"])
            cur.execute(f"DROP DATABASE IF EXISTS {_citar_identificador(db, 'mysql')};")
            cur.execute(f"CREATE DATABASE {_citar_identificador(db, 'mysql')};")
        cur.close()
    finally:
        conn.close()


def validar_en_docker(sql: str, dialecto: Dialecto) -> Tuple[bool, Optional[str]]:
    """
    Ejecuta el script completo en el contenedor Docker correspondiente:
    - PostgreSQL: dentro de una transacción explícita con ROLLBACK final.
    - MySQL: en base temporal sandbox_check (los DDL en MySQL hacen commit implícito).
    """
    sentencias = dividir_sentencias_sql(sql, dialecto)
    if not sentencias:
        return False, "No se encontraron sentencias ejecutables."

    if dialecto == "postgres":
        conn = None
        try:
            conn = conectar_sql("postgres")
            conn.autocommit = False
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
                for stmt in sentencias:
                    cur.execute(stmt)
            conn.rollback()
            return True, None
        except Exception as exc:
            if conn is not None:
                conn.rollback()
            return False, f"[PostgreSQL Docker] {exc}"
        finally:
            if conn is not None:
                conn.close()

    conn = None
    try:
        conn = conectar_sql("mysql")
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("DROP DATABASE IF EXISTS `sandbox_check`;")
        cur.execute("CREATE DATABASE `sandbox_check`;")
        cur.execute("USE `sandbox_check`;")
        for stmt in sentencias:
            cur.execute(stmt)
            if getattr(cur, "with_rows", False):
                cur.fetchall()
        cur.close()
        return True, None
    except Exception as exc:
        return False, f"[MySQL Docker] {exc}"
    finally:
        if conn is not None:
            try:
                cur_clean = conn.cursor()
                cur_clean.execute("DROP DATABASE IF EXISTS `sandbox_check`;")
                cur_clean.close()
            except Exception:
                pass
            conn.close()


def materializar_ddl_y_rutinas(sql_corregido: str, dialecto: Dialecto) -> Tuple[int, List[str]]:
    """
    Aplica DDL, rutinas almacenadas e INSERTs iniciales sobre el sandbox limpio.
    Separa las sentencias SELECT / WITH / CALL / SHOW para ejecutarlas tras el poblado.
    """
    limpiar_sandbox_sql(dialecto)
    sentencias = dividir_sentencias_sql(sql_corregido, dialecto)
    consultas_usuario: List[str] = []
    aplicadas = 0

    conn = conectar_sql(dialecto)
    try:
        cur = conn.cursor()
        for stmt in sentencias:
            if es_consulta_o_llamada(stmt):
                consultas_usuario.append(stmt)
                continue
            cur.execute(stmt)
            if getattr(cur, "with_rows", False):
                cur.fetchall()
            aplicadas += 1
        conn.commit()
        cur.close()
        return aplicadas, consultas_usuario
    except Exception as exc:
        conn.rollback()
        raise RuntimeError(f"Error al materializar DDL/Procedimientos: {exc}") from exc
    finally:
        conn.close()


def inspeccionar_esquema(dialecto: Dialecto) -> Dict[str, Any]:
    """Consulta information_schema en el motor real para obtener tablas, PK, FK, restricciones y rutinas."""
    conn = conectar_sql(dialecto)
    esquema: Dict[str, Any] = {
        "tablas": {},
        "relaciones": [],
        "procedimientos": [],
        "restricciones": [],
    }
    try:
        cur = conn.cursor()
        if dialecto == "postgres":
            _inspeccionar_postgres(cur, esquema)
        else:
            _inspeccionar_mysql(cur, esquema)
        cur.close()
    finally:
        conn.close()
    return esquema


def _inspeccionar_postgres(cur, esquema: Dict[str, Any]) -> None:
    cur.execute(
        """
        SELECT table_name, column_name, data_type, is_nullable, column_default
        FROM information_schema.columns
        WHERE table_schema = 'public'
        ORDER BY table_name, ordinal_position;
        """
    )
    for tabla, col, tipo, nulo, default in cur.fetchall():
        esquema["tablas"].setdefault(tabla, {"columnas": [], "pk": []})
        esquema["tablas"][tabla]["columnas"].append(
            {
                "nombre": col,
                "tipo": tipo,
                "nullable": nulo == "YES",
                "default": default,
            }
        )

    cur.execute(
        """
        SELECT tc.table_name, kcu.column_name
        FROM information_schema.table_constraints AS tc
        JOIN information_schema.key_column_usage AS kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        WHERE tc.constraint_type = 'PRIMARY KEY'
          AND tc.table_schema = 'public'
        ORDER BY tc.table_name, kcu.ordinal_position;
        """
    )
    for tabla, col in cur.fetchall():
        if tabla in esquema["tablas"] and col not in esquema["tablas"][tabla]["pk"]:
            esquema["tablas"][tabla]["pk"].append(col)

    cur.execute(
        """
        SELECT tc.table_name, kcu.column_name, ccu.table_name, ccu.column_name
        FROM information_schema.table_constraints AS tc
        JOIN information_schema.key_column_usage AS kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage AS ccu
          ON ccu.constraint_name = tc.constraint_name
         AND ccu.table_schema = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema = 'public';
        """
    )
    for t_o, c_o, t_d, c_d in cur.fetchall():
        esquema["relaciones"].append(
            {
                "desde_tabla": t_o,
                "desde_columna": c_o,
                "hacia_tabla": t_d,
                "hacia_columna": c_d,
            }
        )

    cur.execute(
        """
        SELECT tc.table_name, tc.constraint_name, tc.constraint_type
        FROM information_schema.table_constraints AS tc
        WHERE tc.table_schema = 'public'
          AND tc.constraint_type IN ('UNIQUE', 'CHECK')
          AND tc.constraint_name NOT LIKE '%_not_null';
        """
    )
    for tabla, nombre, tipo in cur.fetchall():
        esquema["restricciones"].append({"tabla": tabla, "nombre": nombre, "tipo": tipo})

    cur.execute(
        """
        SELECT routine_name, routine_type
        FROM information_schema.routines
        WHERE specific_schema = 'public';
        """
    )
    for nom, tipo in cur.fetchall():
        esquema["procedimientos"].append({"nombre": nom, "tipo": tipo})


def _inspeccionar_mysql(cur, esquema: Dict[str, Any]) -> None:
    db = str(SQL_CONFIG["mysql"]["database"])
    cur.execute(
        """
        SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, IS_NULLABLE, COLUMN_KEY, COLUMN_DEFAULT
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = %s
        ORDER BY TABLE_NAME, ORDINAL_POSITION;
        """,
        (db,),
    )
    for tabla, col, tipo, nulo, key, default in cur.fetchall():
        esquema["tablas"].setdefault(tabla, {"columnas": [], "pk": []})
        esquema["tablas"][tabla]["columnas"].append(
            {
                "nombre": col,
                "tipo": tipo,
                "nullable": nulo == "YES",
                "default": default,
            }
        )
        if key == "PRI" and col not in esquema["tablas"][tabla]["pk"]:
            esquema["tablas"][tabla]["pk"].append(col)

    cur.execute(
        """
        SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
        FROM information_schema.KEY_COLUMN_USAGE
        WHERE TABLE_SCHEMA = %s
          AND REFERENCED_TABLE_NAME IS NOT NULL;
        """,
        (db,),
    )
    for t_o, c_o, t_d, c_d in cur.fetchall():
        esquema["relaciones"].append(
            {
                "desde_tabla": t_o,
                "desde_columna": c_o,
                "hacia_tabla": t_d,
                "hacia_columna": c_d,
            }
        )

    cur.execute(
        """
        SELECT TABLE_NAME, CONSTRAINT_NAME, CONSTRAINT_TYPE
        FROM information_schema.TABLE_CONSTRAINTS
        WHERE TABLE_SCHEMA = %s
          AND CONSTRAINT_TYPE IN ('UNIQUE', 'CHECK');
        """,
        (db,),
    )
    for tabla, nombre, tipo in cur.fetchall():
        esquema["restricciones"].append({"tabla": tabla, "nombre": nombre, "tipo": tipo})

    cur.execute(
        """
        SELECT ROUTINE_NAME, ROUTINE_TYPE
        FROM information_schema.ROUTINES
        WHERE ROUTINE_SCHEMA = %s;
        """,
        (db,),
    )
    for nom, tipo in cur.fetchall():
        esquema["procedimientos"].append({"nombre": nom, "tipo": tipo})


def ejecutar_inserts(
    sentencias: List[str],
    dialecto: Dialecto,
    tablas_verificar: Optional[List[str]] = None,
    cantidad_esperada: Optional[int] = None,
) -> Dict[str, int]:
    """
    Ejecuta un lote de INSERTs en transacción atómica (ROLLBACK si falla alguno o no coincide el conteo).
    Retorna el conteo real por tabla tras la inserción.
    """
    conn = conectar_sql(dialecto)
    conteos: Dict[str, int] = {}
    try:
        if dialecto == "mysql":
            conn.autocommit = False
        cur = conn.cursor()
        for stmt in sentencias:
            cur.execute(stmt)

        if tablas_verificar is not None:
            for tabla in tablas_verificar:
                ident = _citar_identificador(tabla, dialecto)
                cur.execute(f"SELECT COUNT(*) FROM {ident};")
                fila = cur.fetchone()
                conteos[tabla] = int(fila[0]) if fila else 0

            if cantidad_esperada is not None:
                descuadres = {
                    t: c for t, c in conteos.items() if c != cantidad_esperada
                }
                if descuadres:
                    raise ValueError(
                        f"Cantidad de registros distinta a {cantidad_esperada} por tabla: {descuadres}"
                    )

        conn.commit()
        cur.close()
        return conteos
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def contar_registros_por_tabla(tablas: List[str], dialecto: Dialecto) -> Dict[str, int]:
    """Consulta COUNT(*) real de cada tabla para verificar volumen exacto de datos."""
    conteos: Dict[str, int] = {}
    conn = conectar_sql(dialecto)
    try:
        cur = conn.cursor()
        for tabla in tablas:
            ident = _citar_identificador(tabla, dialecto)
            cur.execute(f"SELECT COUNT(*) FROM {ident};")
            fila = cur.fetchone()
            conteos[tabla] = int(fila[0]) if fila else 0
        cur.close()
    finally:
        conn.close()
    return conteos


def leer_datos_tablas(tablas: List[str], dialecto: Dialecto) -> Dict[str, List[Dict[str, Any]]]:
    """Lee todos los registros materializados en cada tabla SQL."""
    datos: Dict[str, List[Dict[str, Any]]] = {}
    conn = conectar_sql(dialecto)
    try:
        cur = conn.cursor()
        for tabla in tablas:
            ident = _citar_identificador(tabla, dialecto)
            cur.execute(f"SELECT * FROM {ident};")
            cols = [d[0] for d in cur.description]
            filas = [dict(zip(cols, fila)) for fila in cur.fetchall()]
            datos[tabla] = json.loads(json.dumps(filas, default=str))
        cur.close()
    finally:
        conn.close()
    return datos


def ejecutar_consultas_sql(
    consultas: List[str],
    esquema: Dict[str, Any],
    dialecto: Dialecto,
) -> List[Dict[str, Any]]:
    """
    Ejecuta las consultas SELECT / CALL del script original.
    Si no había consultas explícitas, ejecuta SELECT * LIMIT 5 por cada tabla.
    """
    consultas_efectivas = list(consultas)
    if not consultas_efectivas:
        consultas_efectivas = [
            f"SELECT * FROM {_citar_identificador(t, dialecto)} LIMIT 5"
            for t in esquema.get("tablas", {})
        ]

    resultados: List[Dict[str, Any]] = []
    conn = conectar_sql(dialecto)
    try:
        cur = conn.cursor()
        for q in consultas_efectivas:
            try:
                cur.execute(q)
                if cur.description:
                    cols = [d[0] for d in cur.description]
                    filas = [dict(zip(cols, f)) for f in cur.fetchall()]
                    filas = json.loads(json.dumps(filas, default=str))
                else:
                    conn.commit()
                    filas = [{"mensaje": "Procedimiento/sentencia ejecutada correctamente (sin filas de retorno)."}]
                resultados.append({"consulta": q, "filas": filas})
            except Exception as exc:
                conn.rollback()
                resultados.append({"consulta": q, "error": str(exc), "filas": []})
        cur.close()
    finally:
        conn.close()
    return resultados
