# Informe Técnico de Evidencias — Persistencia Políglota con Agentes de IA

> **Instrucciones para la entrega:** Completa los datos de los integrantes, ejecuta el pipeline con los scripts de `ejemplos_sql/` con los 5 contenedores levantados, inserta las capturas de pantalla en las secciones indicadas y exporta este documento a PDF (o entrégalo en Markdown dentro del repositorio junto al enlace del video demostrativo).

---

## 1. Información General
- **Asignatura:** Bases de Datos II
- **Integrantes:** *(Completar nombres completos)*
- **Enlace al Video Demostrativo (3–5 min):** *(Pegar enlace aquí)*
- **Repositorio Git:** *(Pegar enlace aquí)*

---

## 2. Arquitectura y Flujo Multi-Agente Implementado

El sistema sigue una arquitectura modular por capas (`config/`, `core/`, `db/`, `agents/`, `ui/`) que separa la interfaz gráfica Tkinter, la lógica determinista de análisis SQL (`sqlglot` + algoritmo topológico de Kahn), la capa de acceso a los 5 motores Docker y los agentes de IA basados en Gemini (`gemini-3.5-flash-lite`).

### Fases del Pipeline
1. **Detección estricta y autocorrección SQL:** Limpia comentarios (`/* */`, `--`, `#`) y literales de texto antes de puntuar patrones ponderados por motor, valida sintaxis con `sqlglot` (respetando `DELIMITER //` y bloques `$$...$$`) y ejecuta contra PostgreSQL (`ROLLBACK`) o MySQL (`sandbox_check`). Ante fallos, el agente corrige iterativamente.
2. **Materialización e inspección:** Aplica DDL y rutinas en el sandbox limpio y consulta directamente `information_schema` para extraer columnas, PK, FK, restricciones y procedimientos.
3. **Poblado sintético con integridad referencial:** Calcula el orden topológico de inserción, genera datos sintéticos con Gemini y verifica transaccionalmente que el `COUNT(*)` real por tabla coincida exactamente con el volumen solicitado (`1–50`).
4. **Migración documental (MongoDB):** Embebe entidades `1:N` dependientes y referencia entidades independientes o relaciones `N:M`, traduciendo las consultas SQL a pipelines de agregación (`aggregate`).
5. **Migración columnar (Apache Cassandra):** Diseña tablas CQL desnormalizadas orientadas a consultas (*query-driven*) con `partition key` y `clustering columns` válidas, cargadas vía `docker exec -i cassandra_destino cqlsh`.
6. **Migración de grafos (Neo4j):** Convierte entidades en nodos con etiquetas y FKs/tablas puente en relaciones dirigidas con propiedades, ejecutando consultas equivalentes en Cypher.

---

## 3. Evidencias de Ejecución en la Interfaz Gráfica

### 3.1 Carga de Script con Errores y Auditoría de Dialecto
*(Insertar captura de la interfaz mostrando el script original cargado, la consola en tiempo real, el dialecto detectado con sus puntajes y la comparativa Original vs Corregido.)*

### 3.2 Resultados SQL, MongoDB, Cassandra y Neo4j en la Aplicación
*(Insertar capturas de las pestañas 2, 3, 4 y 5 mostrando la justificación de modelado de cada agente y las consultas equivalentes ejecutadas.)*

---

## 4. Verificación Directa en Motores Destino

### 4.1 Motor Relacional (DBeaver — PostgreSQL / MySQL)
- **PostgreSQL:** `127.0.0.1:5434` | BD `sandbox` | Usuario `admin`
- **MySQL:** `127.0.0.1:3307` | BD `sandbox` | Usuario `root`
*(Insertar captura de DBeaver mostrando el diagrama ER / tablas pobladas y resultado de `SELECT COUNT(*)`.)*

### 4.2 MongoDB (`mongosh` o MongoDB Compass)
```bash
docker exec -it mongo_destino mongosh --eval "use migracion_poliglota; show collections; db.getCollectionNames().forEach(c => print(c, db[c].countDocuments()))"
```
*(Insertar captura de `mongosh` o MongoDB Compass mostrando documentos embebidos/referenciados.)*

### 4.3 Apache Cassandra (`cqlsh`)
```bash
docker exec -it cassandra_destino cqlsh -e "USE migracion_poliglota; DESCRIBE TABLES; SELECT * FROM <tabla_cql> LIMIT 5;"
```
*(Insertar captura de terminal con `cqlsh` mostrando el keyspace, tablas desnormalizadas y registros.)*

### 4.4 Neo4j Browser (`http://localhost:7474`)
```cypher
MATCH (n)-[r]->(m) RETURN n, r, m LIMIT 50;
```
*(Insertar captura del grafo visual en Neo4j Browser mostrando los nodos y relaciones dirigidas.)*

---

## 5. Conclusiones Técnicas y Decisiones de Modelado
- **Relacional vs NoSQL:** El motor SQL garantiza integridad referencial estricta y transacciones ACID durante la validación y poblado inicial.
- **MongoDB:** Redujo los `JOIN` de relaciones `1:N` fuertes mediante subdocumentos embebidos, manteniendo referencias en relaciones `N:M`.
- **Cassandra:** Evitó `JOIN` mediante tablas desnormalizadas diseñadas específicamente para las cláusulas `WHERE` de las consultas analizadas.
- **Neo4j:** Facilitó la exploración de caminos y relaciones multicapa sin costo de `JOIN` relacional.
