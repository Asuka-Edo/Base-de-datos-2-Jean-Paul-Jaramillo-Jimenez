"""Interfaz gráfica Tkinter para el Orquestador Políglota Multi-Agente."""

import json
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Callable, Dict, Optional

from agents.orchestrator import (
    OrquestadorPoliglota,
    validar_rango_registros,
    verificar_infraestructura,
)
from config.settings import RANGO_REGISTROS_MAX, RANGO_REGISTROS_MIN

DEMO_POSTGRES = """-- Demo PostgreSQL con 3 tablas, procedimiento almacenado y errores deliberados
CREATE TABLE clientes (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    ciudad VARCHAR(80)
);

CREATE TABLE productos (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(120) NOT NULL,
    precio NUMERIC(10,2) NOT NULL CHECK (precio > 0)
);

CREATE TABLE pedidos (
    id SERIAL PRIMARY KEY,
    cliente_id INT REFERENCES clientes(id),
    producto_id INT REFERENCES productos(id),
    cantidad INT NOT NULL DEFAULT 1,
    estado VARCHAR(30) DEFAULT 'PENDIENTE'
    -- Error intencional: falta coma antes de fecha_creacion
    fecha_creacion TIMESTAMPTZ DEFAULT NOW()
);

CREATE OR REPLACE PROCEDURE aprobar_pedido(p_id INT)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE pedidos SET estado = 'APROBADO' WHERE id = p_id;
END;
$$;

CALL aprobar_pedido(1);

SELECT c.nombre AS cliente, pr.nombre AS producto, p.cantidad, p.estado
FROM clientes c
JOIN pedidos p ON c.id = p.cliente_id
JOIN productos pr ON pr.id = p.producto_id;
"""

DEMO_MYSQL = """-- Demo MySQL con 3 tablas, procedimiento con DELIMITER y errores deliberados
CREATE TABLE pacientes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    correo VARCHAR(120) UNIQUE
) ENGINE=InnoDB;

CREATE TABLE medicos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    especialidad VARCHAR(80) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE citas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    paciente_id INT NOT NULL,
    medico_id INT NOT NULL,
    fecha_cita DATETIME NOT NULL,
    estado VARCHAR(30) DEFAULT 'PROGRAMADA'
    -- Error intencional: falta coma antes de FOREIGN KEY y nombre de tabla mal escrito (pacientez)
    FOREIGN KEY (paciente_id) REFERENCES pacientez(id),
    FOREIGN KEY (medico_id) REFERENCES medicos(id)
) ENGINE=InnoDB;

DELIMITER //
CREATE PROCEDURE confirmar_cita(IN p_id INT)
BEGIN
    UPDATE citas SET estado = 'CONFIRMADA' WHERE id = p_id;
END //
DELIMITER ;

CALL confirmar_cita(1);

SELECT pa.nombre AS paciente, m.nombre AS medico, m.especialidad, c.estado
FROM citas c
JOIN pacientes pa ON c.paciente_id = pa.id
JOIN medicos m ON c.medico_id = m.id;
"""


class AplicacionPoliglota(tk.Tk):
    """Ventana principal de orquestación políglota (Tkinter + hilos en segundo plano)."""

    def __init__(self):
        super().__init__()
        self.title("Orquestador Políglota con Agentes IA (SQL + MongoDB + Cassandra + Neo4j)")
        self.geometry("1260x840")
        self.minsize(1020, 680)

        self.orquestador = OrquestadorPoliglota(
            log=self.log_seguro,
            on_progress=self.actualizar_progreso_seguro,
        )
        self._botones_control: list[ttk.Button] = []
        self._ruta_archivo_actual: Optional[Path] = None
        self._ultimo_sql_corregido: str = ""

        self._construir_interfaz()

    def _construir_interfaz(self) -> None:
        # --- FILA 1: Controles principales ---
        barra_top = ttk.Frame(self, padding=(10, 8, 10, 4))
        barra_top.pack(fill=tk.X)

        btn_cargar = ttk.Button(barra_top, text="Cargar archivo .sql", command=self.cargar_archivo)
        btn_cargar.pack(side=tk.LEFT, padx=(0, 6))

        btn_demo_pg = ttk.Button(barra_top, text="Demo PostgreSQL", command=lambda: self.cargar_demo("postgres"))
        btn_demo_pg.pack(side=tk.LEFT, padx=(0, 6))

        btn_demo_my = ttk.Button(barra_top, text="Demo MySQL", command=lambda: self.cargar_demo("mysql"))
        btn_demo_my.pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(
            barra_top,
            text=f"Registros por tabla ({RANGO_REGISTROS_MIN}-{RANGO_REGISTROS_MAX}):",
        ).pack(side=tk.LEFT)
        self.var_registros = tk.StringVar(value="5")
        self.spin_registros = ttk.Spinbox(
            barra_top,
            from_=RANGO_REGISTROS_MIN,
            to=RANGO_REGISTROS_MAX,
            width=5,
            textvariable=self.var_registros,
        )
        self.spin_registros.pack(side=tk.LEFT, padx=(5, 12))

        self.btn_ejecutar = ttk.Button(
            barra_top,
            text="Ejecutar Pipeline Completo",
            command=self.iniciar_pipeline_completo,
        )
        self.btn_ejecutar.pack(side=tk.LEFT, padx=(0, 6))

        btn_docker = ttk.Button(
            barra_top,
            text="Verificar Docker",
            command=self.verificar_docker_async,
        )
        btn_docker.pack(side=tk.LEFT, padx=(0, 10))

        self.var_progreso = tk.DoubleVar(value=0.0)
        self.progreso = ttk.Progressbar(
            barra_top,
            mode="determinate",
            maximum=100,
            variable=self.var_progreso,
            length=180,
        )
        self.progreso.pack(side=tk.RIGHT)

        self.lbl_estado = ttk.Label(barra_top, text="Listo para recibir script SQL")
        self.lbl_estado.pack(side=tk.RIGHT, padx=10)

        # --- FILA 2: Ejecución opcional por fases ---
        barra_fases = ttk.LabelFrame(self, text="Ejecución individual por fases (opcional)", padding=(8, 4))
        barra_fases.pack(fill=tk.X, padx=10, pady=(0, 6))

        fases = [
            ("1. Detectar y Corregir SQL", self._accion_fase_1),
            ("2. Materializar e Inspeccionar", self._accion_fase_2),
            ("3. Poblar y Consultar SQL", self._accion_fase_3),
            ("4. Migrar MongoDB", self._accion_fase_4),
            ("5. Migrar Cassandra", self._accion_fase_5),
            ("6. Migrar Neo4j", self._accion_fase_6),
        ]
        for texto, fn in fases:
            b = ttk.Button(barra_fases, text=texto, command=fn)
            b.pack(side=tk.LEFT, padx=4, pady=2)
            self._botones_control.append(b)

        self._botones_control.extend([btn_cargar, btn_demo_pg, btn_demo_my, self.btn_ejecutar, btn_docker])

        # --- PANEL DIVIDIDO VERTICAL ---
        panel = ttk.PanedWindow(self, orient=tk.VERTICAL)
        panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        marco_entrada = ttk.LabelFrame(
            panel,
            text="Previsualización y Edición de Script SQL (carga un archivo .sql o escribe directamente)",
            padding=5,
        )
        self.txt_entrada = scrolledtext.ScrolledText(marco_entrada, height=11, font=("Consolas", 10))
        self.txt_entrada.pack(fill=tk.BOTH, expand=True)
        panel.add(marco_entrada, weight=1)

        # --- PESTAÑAS DE AUDITORÍA Y RESULTADOS ---
        self.notebook = ttk.Notebook(panel)
        self.txt_consola = self._crear_pestana_texto("1. Consola y Auditoría")

        # Pestaña 2: comparativa Original vs Corregido + Resultados SQL + botón descarga
        tab_sql = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(tab_sql, text="2. SQL Original vs Corregido y Resultados")

        barra_sql = ttk.Frame(tab_sql)
        barra_sql.pack(fill=tk.X, pady=(0, 5))
        self.btn_descargar_sql = ttk.Button(
            barra_sql,
            text="Guardar / Descargar SQL Corregido",
            command=self.guardar_sql_corregido,
            state=tk.DISABLED,
        )
        self.btn_descargar_sql.pack(side=tk.LEFT)
        ttk.Label(
            barra_sql,
            text="Comparación lado a lado del script original vs corregido y resultados reales en Docker.",
        ).pack(side=tk.LEFT, padx=10)

        paned_sql = ttk.PanedWindow(tab_sql, orient=tk.VERTICAL)
        paned_sql.pack(fill=tk.BOTH, expand=True)

        comparador = ttk.PanedWindow(paned_sql, orient=tk.HORIZONTAL)
        f_orig = ttk.LabelFrame(comparador, text="Script Original", padding=4)
        self.txt_sql_orig_cmp = scrolledtext.ScrolledText(f_orig, font=("Consolas", 9), state=tk.DISABLED)
        self.txt_sql_orig_cmp.pack(fill=tk.BOTH, expand=True)
        comparador.add(f_orig, weight=1)

        f_corr = ttk.LabelFrame(comparador, text="Script Corregido", padding=4)
        self.txt_sql_corr_cmp = scrolledtext.ScrolledText(f_corr, font=("Consolas", 9), state=tk.DISABLED)
        self.txt_sql_corr_cmp.pack(fill=tk.BOTH, expand=True)
        comparador.add(f_corr, weight=1)
        paned_sql.add(comparador, weight=2)

        f_res_sql = ttk.LabelFrame(paned_sql, text="Resultados de Ejecución en Motor SQL", padding=4)
        self.txt_sql_resultados = scrolledtext.ScrolledText(f_res_sql, font=("Consolas", 9), state=tk.DISABLED)
        self.txt_sql_resultados.pack(fill=tk.BOTH, expand=True)
        paned_sql.add(f_res_sql, weight=1)

        self.txt_mongo = self._crear_pestana_texto("3. MongoDB (Documental)")
        self.txt_cassandra = self._crear_pestana_texto("4. Apache Cassandra (Columnar)")
        self.txt_neo4j = self._crear_pestana_texto("5. Neo4j (Grafos)")

        panel.add(self.notebook, weight=2)

    def _crear_pestana_texto(self, titulo: str) -> scrolledtext.ScrolledText:
        frame = ttk.Frame(self.notebook, padding=5)
        txt = scrolledtext.ScrolledText(frame, font=("Consolas", 10), state=tk.DISABLED)
        txt.pack(fill=tk.BOTH, expand=True)
        self.notebook.add(frame, text=titulo)
        return txt

    def _escribir_texto(self, widget: scrolledtext.ScrolledText, contenido: str, limpiar: bool = True) -> None:
        widget.config(state=tk.NORMAL)
        if limpiar:
            widget.delete("1.0", tk.END)
        widget.insert(tk.END, contenido)
        widget.see(tk.END)
        widget.config(state=tk.DISABLED)

    def log_seguro(self, mensaje: str) -> None:
        self.after(0, lambda: self._escribir_texto(self.txt_consola, mensaje + "\n", limpiar=False))

    def actualizar_progreso_seguro(self, porcentaje: int, estado: str) -> None:
        def _upd():
            self.var_progreso.set(porcentaje)
            self.lbl_estado.config(text=estado)

        self.after(0, _upd)

    def _set_ocupado(self, ocupado: bool, texto_estado: Optional[str] = None) -> None:
        estado_btn = tk.DISABLED if ocupado else tk.NORMAL
        for b in self._botones_control:
            b.config(state=estado_btn)
        if texto_estado:
            self.lbl_estado.config(text=texto_estado)

    def _leer_cantidad_registros(self) -> Optional[int]:
        crudo = self.var_registros.get().strip()
        try:
            valor = int(crudo)
            return validar_rango_registros(valor)
        except ValueError as exc:
            messagebox.showwarning(
                "Volumen de datos inválido",
                f"Ingresa un número entero entre {RANGO_REGISTROS_MIN} y {RANGO_REGISTROS_MAX}.\nDetalle: {exc}",
            )
            return None

    def cargar_archivo(self) -> None:
        ruta = filedialog.askopenfilename(
            title="Seleccionar script SQL",
            filetypes=[("Archivos SQL", "*.sql"), ("Todos los archivos", "*.*")],
        )
        if not ruta:
            return
        self._ruta_archivo_actual = Path(ruta)
        contenido = self._ruta_archivo_actual.read_text(encoding="utf-8")
        self.txt_entrada.delete("1.0", tk.END)
        self.txt_entrada.insert(tk.END, contenido)
        self.lbl_estado.config(text=f"Cargado: {self._ruta_archivo_actual.name}")

    def cargar_demo(self, tipo: str) -> None:
        self._ruta_archivo_actual = None
        contenido = DEMO_POSTGRES if tipo == "postgres" else DEMO_MYSQL
        self.txt_entrada.delete("1.0", tk.END)
        self.txt_entrada.insert(tk.END, contenido)
        etiqueta = "PostgreSQL + Procedimiento" if tipo == "postgres" else "MySQL + DELIMITER"
        self.lbl_estado.config(text=f"Demo cargada ({etiqueta})")

    def guardar_sql_corregido(self) -> None:
        if not self._ultimo_sql_corregido:
            return
        nombre_sugerido = (
            f"{self._ruta_archivo_actual.stem}_corregido.sql"
            if self._ruta_archivo_actual
            else "script_corregido.sql"
        )
        destino = filedialog.asksaveasfilename(
            title="Guardar script SQL corregido",
            defaultextension=".sql",
            initialfile=nombre_sugerido,
            filetypes=[("Archivos SQL", "*.sql"), ("Todos los archivos", "*.*")],
        )
        if destino:
            Path(destino).write_text(self._ultimo_sql_corregido, encoding="utf-8")
            messagebox.showinfo("Archivo guardado", f"Script corregido guardado en:\n{destino}")

    def verificar_docker_async(self) -> None:
        self._set_ocupado(True, "Verificando contenedores Docker...")
        self._escribir_texto(self.txt_consola, "=== VERIFICACIÓN DE INFRAESTRUCTURA DOCKER ===\n", limpiar=False)
        self.notebook.select(0)

        def _tarea():
            try:
                res = verificar_infraestructura()
                for motor, info in res.items():
                    marca = "OK" if info["ok"] else "FALLO"
                    self.log_seguro(f"  [{marca}] {motor}: {info['detalle']}")
            finally:
                self.after(0, lambda: self._set_ocupado(False, "Verificación finalizada"))

        threading.Thread(target=_tarea, daemon=True).start()

    def _lanzar_en_hilo(self, nombre_tarea: str, trabajo: Callable[[], None], al_finalizar: Callable[[], None]) -> None:
        self._set_ocupado(True, nombre_tarea)
        self.notebook.select(0)

        def _runner():
            try:
                trabajo()
                self.after(0, al_finalizar)
            except Exception as exc:
                self.log_seguro(f"\n[ERROR] {exc}")
                self.after(0, lambda err=str(exc): messagebox.showerror("Error en Pipeline", err))
            finally:
                self.after(0, lambda: self._set_ocupado(False, "Proceso finalizado"))

        threading.Thread(target=_runner, daemon=True).start()

    def iniciar_pipeline_completo(self) -> None:
        sql = self.txt_entrada.get("1.0", tk.END).strip()
        if not sql:
            messagebox.showwarning("Script vacío", "Escribe, pega o carga un script SQL antes de ejecutar.")
            return
        registros = self._leer_cantidad_registros()
        if registros is None:
            return

        self._limpiar_paneles_salida()
        self.var_progreso.set(0)

        def _trabajo():
            self.orquestador.ejecutar_todo(sql, registros)

        self._lanzar_en_hilo(
            "Ejecutando pipeline completo...",
            _trabajo,
            lambda: self._refrescar_vistas(seleccionar_tab=0),
        )

    def _accion_fase_1(self) -> None:
        sql = self.txt_entrada.get("1.0", tk.END).strip()
        if not sql:
            messagebox.showwarning("Script vacío", "Escribe, pega o carga un script SQL antes de ejecutar.")
            return
        self._limpiar_paneles_salida()
        self._lanzar_en_hilo(
            "Ejecutando Fase 1...",
            lambda: self.orquestador.fase_1_detectar_y_corregir(sql),
            lambda: self._refrescar_vistas(seleccionar_tab=1),
        )

    def _accion_fase_2(self) -> None:
        self._lanzar_en_hilo(
            "Ejecutando Fase 2...",
            self.orquestador.fase_2_materializar_e_inspeccionar,
            lambda: self._refrescar_vistas(seleccionar_tab=0),
        )

    def _accion_fase_3(self) -> None:
        registros = self._leer_cantidad_registros()
        if registros is None:
            return
        self._lanzar_en_hilo(
            "Ejecutando Fase 3...",
            lambda: self.orquestador.fase_3_poblar_y_consultar(registros),
            lambda: self._refrescar_vistas(seleccionar_tab=1),
        )

    def _accion_fase_4(self) -> None:
        self._lanzar_en_hilo(
            "Ejecutando Fase 4 (MongoDB)...",
            self.orquestador.fase_4_migrar_mongodb,
            lambda: self._refrescar_vistas(seleccionar_tab=2),
        )

    def _accion_fase_5(self) -> None:
        self._lanzar_en_hilo(
            "Ejecutando Fase 5 (Cassandra)...",
            self.orquestador.fase_5_migrar_cassandra,
            lambda: self._refrescar_vistas(seleccionar_tab=3),
        )

    def _accion_fase_6(self) -> None:
        self._lanzar_en_hilo(
            "Ejecutando Fase 6 (Neo4j)...",
            self.orquestador.fase_6_migrar_neo4j,
            lambda: self._refrescar_vistas(seleccionar_tab=4),
        )

    def _limpiar_paneles_salida(self) -> None:
        self._ultimo_sql_corregido = ""
        self.btn_descargar_sql.config(state=tk.DISABLED)
        for w in (
            self.txt_consola,
            self.txt_sql_orig_cmp,
            self.txt_sql_corr_cmp,
            self.txt_sql_resultados,
            self.txt_mongo,
            self.txt_cassandra,
            self.txt_neo4j,
        ):
            self._escribir_texto(w, "", limpiar=True)

    def _refrescar_vistas(self, seleccionar_tab: int = 0) -> None:
        res: Dict[str, Any] = self.orquestador.estado
        if not res:
            return

        # --- Tab 1: Resumen estructurado de auditoría ---
        if "detalles_dialecto" in res:
            det = res["detalles_dialecto"]
            lineas = [
                "\n================ RESUMEN DE AUDITORÍA ================",
                f"Dialecto detectado : {det['dialecto'].upper()}",
                f"Puntaje MySQL      : {det['puntos_mysql']} pts | Patrones: {', '.join(det['hallazgos_mysql']) or 'Ninguno'}",
                f"Puntaje PostgreSQL : {det['puntos_postgres']} pts | Patrones: {', '.join(det['hallazgos_postgres']) or 'Ninguno'}",
            ]
            if "esquema" in res:
                esq = res["esquema"]
                lineas.append("\n--- TABLAS, PK Y FK VERIFICADAS (information_schema) ---")
                for t, info in esq.get("tablas", {}).items():
                    cols_str = ", ".join(f"{c['nombre']}:{c['tipo']}" for c in info.get("columnas", []))
                    lineas.append(f"  * {t} | PK={info.get('pk')} | Columnas=[{cols_str}]")
                lineas.append(f"  Relaciones FK  : {json.dumps(esq.get('relaciones', []), ensure_ascii=False)}")
                lineas.append(f"  Procedimientos : {json.dumps(esq.get('procedimientos', []), ensure_ascii=False)}")
            if "conteos_sql" in res:
                lineas.append(f"  Orden topológico: {' -> '.join(res.get('orden_topologico', []))}")
                lineas.append(f"  Conteo real filas: {json.dumps(res['conteos_sql'], ensure_ascii=False)}")
            lineas.append("======================================================\n")
            self._escribir_texto(self.txt_consola, "\n".join(lineas), limpiar=False)

        # --- Tab 2: SQL Original vs Corregido y Resultados ---
        if "sql_original" in res:
            self._escribir_texto(self.txt_sql_orig_cmp, res["sql_original"])
        if "sql_corregido" in res:
            self._ultimo_sql_corregido = res["sql_corregido"]
            self._escribir_texto(self.txt_sql_corr_cmp, self._ultimo_sql_corregido)
            self.btn_descargar_sql.config(state=tk.NORMAL)

        if "resultados_sql" in res:
            bloque_sql = ""
            for item in res["resultados_sql"]:
                bloque_sql += f">> CONSULTA: {item['consulta']}\n"
                if "error" in item:
                    bloque_sql += f"   ERROR: {item['error']}\n\n"
                else:
                    bloque_sql += json.dumps(item["filas"], indent=2, ensure_ascii=False) + "\n\n"
            self._escribir_texto(self.txt_sql_resultados, bloque_sql)

        # --- Tab 3: MongoDB ---
        if "mongodb" in res:
            m = res["mongodb"]
            bloque_mongo = (
                f"=== JUSTIFICACIÓN DE MODELADO MONGODB ===\n{m.get('justificacion', '')}\n\n"
                f"Colecciones creadas (documentos): {json.dumps(m.get('colecciones', {}), ensure_ascii=False)}\n\n"
                "=== CONSULTAS EQUIVALENTES Y RESULTADOS ===\n"
            )
            for q in m.get("consultas", []):
                bloque_mongo += f"\n>> SQL ORIGINAL  : {q.get('sql_original', '')}\n"
                bloque_mongo += f">> MONGO PIPELINE: {q.get('consulta_mongo', '')}\n"
                if "error" in q:
                    bloque_mongo += f"   ERROR: {q['error']}\n"
                else:
                    bloque_mongo += json.dumps(q.get("resultados", []), indent=2, ensure_ascii=False) + "\n"
            self._escribir_texto(self.txt_mongo, bloque_mongo)

        # --- Tab 4: Cassandra ---
        if "cassandra" in res:
            c = res["cassandra"]
            bloque_cass = (
                f"=== JUSTIFICACIÓN DE MODELADO APACHE CASSANDRA ===\n{c.get('justificacion', '')}\n\n"
                "Tablas CQL creadas:\n" + "\n".join(c.get("tablas", [])) + "\n\n"
                "=== CONSULTAS EQUIVALENTES CQL Y RESULTADOS ===\n"
            )
            for q in c.get("consultas", []):
                bloque_cass += f"\n>> SQL ORIGINAL: {q.get('sql_original', '')}\n"
                bloque_cass += f">> CONSULTA CQL: {q.get('cql', '')}\n"
                if "error" in q:
                    bloque_cass += f"   ERROR: {q['error']}\n"
                else:
                    bloque_cass += q.get("salida_cqlsh", "") + "\n"
            self._escribir_texto(self.txt_cassandra, bloque_cass)

        # --- Tab 5: Neo4j ---
        if "neo4j" in res:
            n = res["neo4j"]
            bloque_neo = (
                f"=== JUSTIFICACIÓN DE MODELADO NEO4J ===\n{n.get('justificacion', '')}\n\n"
                f"Grafo cargado: {n.get('nodos', 0)} nodos y {n.get('relaciones', 0)} relaciones "
                "(inspección visual en http://localhost:7474)\n\n"
                "=== CONSULTAS EQUIVALENTES CYPHER Y RESULTADOS ===\n"
            )
            for q in n.get("consultas", []):
                bloque_neo += f"\n>> SQL ORIGINAL   : {q.get('sql_original', '')}\n"
                bloque_neo += f">> CONSULTA CYPHER: {q.get('cypher', '')}\n"
                if "error" in q:
                    bloque_neo += f"   ERROR: {q['error']}\n"
                else:
                    bloque_neo += json.dumps(q.get("resultados", []), indent=2, ensure_ascii=False) + "\n"
            self._escribir_texto(self.txt_neo4j, bloque_neo)

        self.notebook.select(seleccionar_tab)
