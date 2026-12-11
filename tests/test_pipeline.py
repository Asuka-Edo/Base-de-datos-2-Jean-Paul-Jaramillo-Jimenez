"""Pruebas unitarias para el análisis SQL, topología, validación de rango y orquestación."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from agents.orchestrator import OrquestadorPoliglota, validar_rango_registros
from core.sql_analyzer import (
    detectar_dialecto,
    dividir_sentencias_sql,
    limpiar_sql_para_deteccion,
)
from core.topology import analizar_cardinalidad, orden_topologico_tablas


class TestSqlAnalyzer(unittest.TestCase):
    def test_limpiar_ignora_comentarios_y_literales(self):
        sql = """
        -- SERIAL AUTO_INCREMENT ENGINE=InnoDB
        /* CREATE EXTENSION uuid; */
        SELECT 'AUTO_INCREMENT ::int ILIKE' AS texto, id FROM usuarios;
        """
        limpio = limpiar_sql_para_deteccion(sql)
        self.assertNotIn("AUTO_INCREMENT", limpio)
        self.assertNotIn("SERIAL", limpio)
        self.assertNotIn("ILIKE", limpio)
        self.assertIn("SELECT", limpio)

    def test_detectar_dialecto_postgres_con_procedimiento(self):
        sql = """
        CREATE TABLE clientes (
            id SERIAL PRIMARY KEY,
            nombre VARCHAR(100) NOT NULL,
            creado TIMESTAMPTZ DEFAULT NOW()
        );
        CREATE OR REPLACE PROCEDURE saludar()
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE NOTICE 'Hola';
        END;
        $$;
        """
        dialecto, detalles = detectar_dialecto(sql)
        self.assertEqual(dialecto, "postgres")
        self.assertGreater(detalles["puntos_postgres"], detalles["puntos_mysql"])

    def test_detectar_dialecto_mysql_con_delimiter(self):
        sql = """
        CREATE TABLE `pacientes` (
            `id` INT AUTO_INCREMENT PRIMARY KEY,
            `nombre` VARCHAR(100) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

        DELIMITER //
        CREATE PROCEDURE `p_test`()
        BEGIN
            SELECT 1;
        END //
        DELIMITER ;
        """
        dialecto, detalles = detectar_dialecto(sql)
        self.assertEqual(dialecto, "mysql")
        self.assertGreater(detalles["puntos_mysql"], detalles["puntos_postgres"])

    def test_dividir_sentencias_postgres_respeta_dollar_y_comillas(self):
        sql = """
        CREATE TABLE t1 (id SERIAL PRIMARY KEY, nota TEXT);
        CREATE OR REPLACE PROCEDURE p1()
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO t1(nota) VALUES ('Hola; mundo''s');
        END;
        $$;
        SELECT * FROM t1;
        """
        stmts = dividir_sentencias_sql(sql, "postgres")
        self.assertEqual(len(stmts), 3)
        self.assertTrue(stmts[1].startswith("CREATE OR REPLACE PROCEDURE"))
        self.assertEqual(stmts[2], "SELECT * FROM t1")

    def test_dividir_sentencias_mysql_respeta_delimiter(self):
        sql = """
        CREATE TABLE t1 (id INT AUTO_INCREMENT PRIMARY KEY);
        DELIMITER //
        CREATE PROCEDURE p1()
        BEGIN
            SELECT 1;
            SELECT 2;
        END //
        DELIMITER ;
        CALL p1();
        """
        stmts = dividir_sentencias_sql(sql, "mysql")
        self.assertEqual(len(stmts), 3)
        self.assertIn("SELECT 1;", stmts[1])
        self.assertIn("SELECT 2;", stmts[1])
        self.assertEqual(stmts[2], "CALL p1()")


class TestTopologyAndValidation(unittest.TestCase):
    def test_orden_topologico_padres_antes_que_hijos(self):
        esquema = {
            "tablas": {
                "pedidos": {"columnas": [{"nombre": "id"}, {"nombre": "cliente_id"}], "pk": ["id"]},
                "detalle": {"columnas": [{"nombre": "pedido_id"}, {"nombre": "producto_id"}], "pk": ["pedido_id", "producto_id"]},
                "clientes": {"columnas": [{"nombre": "id"}], "pk": ["id"]},
                "productos": {"columnas": [{"nombre": "id"}], "pk": ["id"]},
            },
            "relaciones": [
                {"desde_tabla": "pedidos", "desde_columna": "cliente_id", "hacia_tabla": "clientes", "hacia_columna": "id"},
                {"desde_tabla": "detalle", "desde_columna": "pedido_id", "hacia_tabla": "pedidos", "hacia_columna": "id"},
                {"desde_tabla": "detalle", "desde_columna": "producto_id", "hacia_tabla": "productos", "hacia_columna": "id"},
            ],
        }
        orden = orden_topologico_tablas(esquema)
        self.assertLess(orden.index("clientes"), orden.index("pedidos"))
        self.assertLess(orden.index("pedidos"), orden.index("detalle"))
        self.assertLess(orden.index("productos"), orden.index("detalle"))

        card = analizar_cardinalidad(esquema)
        self.assertIn("detalle", card["tablas_puente_nm"])

    def test_validar_rango_registros(self):
        self.assertEqual(validar_rango_registros(1), 1)
        self.assertEqual(validar_rango_registros(50), 50)
        with self.assertRaises(ValueError):
            validar_rango_registros(0)
        with self.assertRaises(ValueError):
            validar_rango_registros(51)
        with self.assertRaises(ValueError):
            validar_rango_registros(True)  # type: ignore


class TestOrchestratorMocked(unittest.TestCase):
    @patch("agents.orchestrator.agente_migrar_y_consultar_neo4j")
    @patch("agents.orchestrator.agente_migrar_y_consultar_cassandra")
    @patch("agents.orchestrator.agente_migrar_y_consultar_mongodb")
    @patch("agents.orchestrator.ejecutar_consultas_sql")
    @patch("agents.orchestrator.agente_poblar_sql")
    @patch("agents.orchestrator.inspeccionar_esquema")
    @patch("agents.orchestrator.materializar_ddl_y_rutinas")
    @patch("agents.orchestrator.agente_revisar_y_corregir")
    @patch("agents.orchestrator.obtener_cliente_gemini")
    def test_flujo_completo_mockeado(
        self,
        mock_client,
        mock_revisar,
        mock_mat,
        mock_insp,
        mock_poblar,
        mock_qsql,
        mock_mongo,
        mock_cass,
        mock_neo,
    ):
        mock_client.return_value = object()
        mock_revisar.return_value = "CREATE TABLE clientes (id SERIAL PRIMARY KEY);"
        mock_mat.return_value = (1, ["SELECT * FROM clientes;"])
        mock_insp.return_value = {
            "tablas": {"clientes": {"columnas": [{"nombre": "id", "tipo": "integer", "nullable": False}], "pk": ["id"]}},
            "relaciones": [],
            "procedimientos": [],
        }
        mock_poblar.return_value = {
            "orden_topologico": ["clientes"],
            "conteos": {"clientes": 3},
            "datos": {"clientes": [{"id": 1}, {"id": 2}, {"id": 3}]},
        }
        mock_qsql.return_value = [{"consulta": "SELECT * FROM clientes;", "filas": [{"id": 1}]}]
        mock_mongo.return_value = {"justificacion": "ok", "colecciones": {"clientes": 3}, "consultas": []}
        mock_cass.return_value = {"justificacion": "ok", "tablas": ["CREATE TABLE ..."], "consultas": []}
        mock_neo.return_value = {"justificacion": "ok", "nodos": 3, "relaciones": 0, "consultas": []}

        logs = []
        orq = OrquestadorPoliglota(log=logs.append)
        res = orq.ejecutar_todo("CREATE TABLE clientes (id SERIAL PRIMARY KEY);", 3)

        self.assertEqual(res["dialecto"], "postgres")
        self.assertEqual(res["conteos_sql"]["clientes"], 3)
        self.assertIn("mongodb", res)
        self.assertIn("cassandra", res)
        self.assertIn("neo4j", res)


if __name__ == "__main__":
    unittest.main()
