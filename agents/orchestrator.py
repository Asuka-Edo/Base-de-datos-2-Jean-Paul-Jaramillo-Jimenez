"""Orquestador secuencial y por fases del pipeline multi-agente políglota."""

from typing import Any, Callable, Dict, List, Optional

from config.settings import Dialecto, RANGO_REGISTROS_MAX, RANGO_REGISTROS_MIN
from core.sql_analyzer import detectar_dialecto
from db.nosql_connections import (
    verificar_conexion_cassandra,
    verificar_conexion_mongo,
    verificar_conexion_neo4j,
)
from db.sql_connections import (
    ejecutar_consultas_sql,
    inspeccionar_esquema,
    materializar_ddl_y_rutinas,
    verificar_conexion_sql,
)
from .gemini_client import obtener_cliente_gemini, verificar_conexion_gemini
from .nosql_agents import (
    agente_migrar_y_consultar_cassandra,
    agente_migrar_y_consultar_mongodb,
    agente_migrar_y_consultar_neo4j,
)
from .sql_agent import agente_poblar_sql, agente_revisar_y_corregir

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, str], None]


def validar_rango_registros(registros: int) -> int:
    """Valida que la cantidad de registros solicitada esté dentro del rango permitido."""
    if not isinstance(registros, int) or isinstance(registros, bool):
        raise ValueError("La cantidad de registros debe ser un número entero.")
    if registros < RANGO_REGISTROS_MIN or registros > RANGO_REGISTROS_MAX:
        raise ValueError(
            f"La cantidad de registros debe estar entre {RANGO_REGISTROS_MIN} y {RANGO_REGISTROS_MAX}."
        )
    return registros


def verificar_infraestructura() -> Dict[str, Dict[str, Any]]:
    """Verifica el estado de Gemini API y de los 5 contenedores definidos en docker-compose.yml."""
    checks = {
        "Gemini API": verificar_conexion_gemini(),
        "PostgreSQL": verificar_conexion_sql("postgres"),
        "MySQL": verificar_conexion_sql("mysql"),
        "MongoDB": verificar_conexion_mongo(),
        "Cassandra": verificar_conexion_cassandra(),
        "Neo4j": verificar_conexion_neo4j(),
    }
    return {
        nombre: {"ok": ok, "detalle": detalle}
        for nombre, (ok, detalle) in checks.items()
    }


class OrquestadorPoliglota:
    """Mantiene el estado de sesión y permite ejecutar el flujo completo o fase por fase."""

    def __init__(self, log: LogFn, on_progress: Optional[ProgressFn] = None):
        self.log = log
        self.on_progress = on_progress or (lambda _pct, _msg: None)
        self.estado: Dict[str, Any] = {}

    def reiniciar_estado(self) -> None:
        self.estado = {}

    def fase_1_detectar_y_corregir(self, sql_original: str) -> Dict[str, Any]:
        if not sql_original or not sql_original.strip():
            raise ValueError("El script SQL está vacío.")

        self.on_progress(10, "Fase 1: Detectando dialecto y validando SQL...")
        dialecto, detalles = detectar_dialecto(sql_original)
        self.log(
            f"[Fase 1] Dialecto detectado: {dialecto.upper()} "
            f"(MySQL={detalles['puntos_mysql']} pts | Postgres={detalles['puntos_postgres']} pts)"
        )

        client = obtener_cliente_gemini()
        sql_corregido = agente_revisar_y_corregir(client, sql_original, dialecto, self.log)

        self.estado.update(
            {
                "sql_original": sql_original,
                "dialecto": dialecto,
                "detalles_dialecto": detalles,
                "sql_corregido": sql_corregido,
            }
        )
        self.on_progress(22, "Fase 1 completada")
        return self.estado

    def fase_2_materializar_e_inspeccionar(self) -> Dict[str, Any]:
        self._requerir("sql_corregido", "Ejecuta primero la Fase 1 (Detección y corrección SQL).")
        dialecto: Dialecto = self.estado["dialecto"]
        sql_corregido: str = self.estado["sql_corregido"]

        self.on_progress(35, "Fase 2: Materializando DDL e inspeccionando information_schema...")
        aplicadas, consultas_usuario = materializar_ddl_y_rutinas(sql_corregido, dialecto)
        self.log(
            f"[Fase 2] Materializadas {aplicadas} sentencias DDL/Rutinas en {dialecto.upper()}. "
            f"Consultas/CALL detectadas: {len(consultas_usuario)}"
        )

        esquema = inspeccionar_esquema(dialecto)
        self.log(
            f"[Fase 2] Inspección real: {len(esquema['tablas'])} tablas | "
            f"{len(esquema['relaciones'])} FKs | {len(esquema['procedimientos'])} procedimientos/funciones."
        )

        self.estado.update(
            {
                "consultas_usuario": consultas_usuario,
                "esquema": esquema,
            }
        )
        self.on_progress(45, "Fase 2 completada")
        return self.estado

    def fase_3_poblar_y_consultar(self, registros_por_tabla: int) -> Dict[str, Any]:
        validar_rango_registros(registros_por_tabla)
        self._requerir("esquema", "Ejecuta primero la Fase 2 (Materialización e inspección).")

        client = obtener_cliente_gemini()
        dialecto: Dialecto = self.estado["dialecto"]
        esquema: Dict[str, Any] = self.estado["esquema"]
        consultas_usuario: List[str] = self.estado.get("consultas_usuario", [])

        self.on_progress(55, f"Fase 3: Poblando {registros_por_tabla} registros/tabla...")
        poblado = agente_poblar_sql(client, esquema, dialecto, registros_por_tabla, self.log)
        resultados_sql = ejecutar_consultas_sql(consultas_usuario, esquema, dialecto)
        self.log(
            f"[Fase 3] Ejecutadas {len(resultados_sql)} consultas/procedimientos en {dialecto.upper()}."
        )

        self.estado.update(
            {
                "registros_por_tabla": registros_por_tabla,
                "orden_topologico": poblado["orden_topologico"],
                "conteos_sql": poblado["conteos"],
                "datos_sql": poblado["datos"],
                "resultados_sql": resultados_sql,
                "consultas_efectivas": [r["consulta"] for r in resultados_sql],
            }
        )
        self.on_progress(65, "Fase 3 completada")
        return self.estado

    def fase_4_migrar_mongodb(self) -> Dict[str, Any]:
        self._requerir("datos_sql", "Ejecuta primero la Fase 3 (Poblado SQL).")
        client = obtener_cliente_gemini()
        self.on_progress(75, "Fase 4: Migrando y consultando en MongoDB...")
        res_mongo = agente_migrar_y_consultar_mongodb(
            client,
            self.estado["esquema"],
            self.estado["datos_sql"],
            self.estado["consultas_efectivas"],
            self.log,
        )
        self.estado["mongodb"] = res_mongo
        self.on_progress(80, "Fase 4 completada")
        return res_mongo

    def fase_5_migrar_cassandra(self) -> Dict[str, Any]:
        self._requerir("datos_sql", "Ejecuta primero la Fase 3 (Poblado SQL).")
        client = obtener_cliente_gemini()
        self.on_progress(85, "Fase 5: Diseñando modelo columnar y cargando Apache Cassandra...")
        res_cassandra = agente_migrar_y_consultar_cassandra(
            client,
            self.estado["esquema"],
            self.estado["datos_sql"],
            self.estado["consultas_efectivas"],
            self.log,
        )
        self.estado["cassandra"] = res_cassandra
        self.on_progress(92, "Fase 5 completada")
        return res_cassandra

    def fase_6_migrar_neo4j(self) -> Dict[str, Any]:
        self._requerir("datos_sql", "Ejecuta primero la Fase 3 (Poblado SQL).")
        client = obtener_cliente_gemini()
        self.on_progress(95, "Fase 6: Construyendo grafo y ejecutando Cypher en Neo4j...")
        res_neo4j = agente_migrar_y_consultar_neo4j(
            client,
            self.estado["esquema"],
            self.estado["datos_sql"],
            self.estado["consultas_efectivas"],
            self.log,
        )
        self.estado["neo4j"] = res_neo4j
        self.on_progress(100, "Pipeline políglota completado")
        return res_neo4j

    def ejecutar_todo(self, sql_original: str, registros_por_tabla: int) -> Dict[str, Any]:
        validar_rango_registros(registros_por_tabla)
        self.reiniciar_estado()
        self.fase_1_detectar_y_corregir(sql_original)
        self.fase_2_materializar_e_inspeccionar()
        self.fase_3_poblar_y_consultar(registros_por_tabla)
        self.fase_4_migrar_mongodb()
        self.fase_5_migrar_cassandra()
        self.fase_6_migrar_neo4j()
        self.log("\n=== PIPELINE POLÍGLOTA COMPLETADO CON ÉXITO ===")
        return dict(self.estado)

    def _requerir(self, clave: str, mensaje: str) -> None:
        if clave not in self.estado:
            raise RuntimeError(mensaje)


def ejecutar_pipeline_completo(
    sql_original: str,
    registros_por_tabla: int,
    log: LogFn,
    on_progress: Optional[ProgressFn] = None,
) -> Dict[str, Any]:
    """Atajo funcional compatible con la firma de referencia para ejecutar las 6 fases."""
    orquestador = OrquestadorPoliglota(log=log, on_progress=on_progress)
    return orquestador.ejecutar_todo(sql_original, registros_por_tabla)
