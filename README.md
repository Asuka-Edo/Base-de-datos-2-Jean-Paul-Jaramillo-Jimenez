# Proyecto Final: Orquestador de Persistencia Políglota con Agentes de IA

Aplicación modular en Python con interfaz gráfica **Tkinter** que orquesta un pipeline multi-agente (Gemini + `sqlglot`) sobre **5 motores en Docker** (**PostgreSQL**, **MySQL**, **MongoDB**, **Apache Cassandra** y **Neo4j**).

## Arquitectura del Proyecto (Separación por Capas)

```text
proyecto_poliglota/
├── config/
│   └── settings.py           # Variables de entorno, puertos Docker y patrones ponderados SQL
├── core/
│   ├── sql_analyzer.py       # Limpieza léxica, detección de dialecto, parser (DELIMITER / $$), sqlglot
│   └── topology.py           # Orden topológico (Kahn) y análisis de cardinalidad (1:N vs N:M)
├── db/
│   ├── sql_connections.py    # Conexiones PostgreSQL/MySQL, validación ROLLBACK, information_schema
│   └── nosql_connections.py  # Ejecución en MongoDB (pymongo), Cassandra (cqlsh UTF-8) y Neo4j
├── agents/
│   ├── gemini_client.py      # Cliente seguro google-genai desde .env
│   ├── sql_agent.py          # Fase 1 (autocorrección SQL) y Fase 3 (poblado topológico exacto)
│   ├── nosql_agents.py       # Fases 4, 5 y 6 (modelado y consultas equivalentes en NoSQL)
│   └── orchestrator.py       # Orquestador completo y paso a paso por fases
├── ui/
│   └── app_gui.py            # Interfaz Tkinter no bloqueante (hilos + visor de auditoría)
├── ejemplos_sql/             # Batería de scripts SQL con PK/FK y errores intencionales
├── tests/                    # Pruebas unitarias automatizadas
├── docker-compose.yml        # Orquestación de los 5 contenedores
├── requirements.txt          # Dependencias Python
├── .env.example              # Plantilla de configuración (sin claves reales)
├── .gitignore                # Exclusión de venv, __pycache__, .env y temporales
├── INFORME_TECNICO.md        # Plantilla de informe técnico de evidencias
└── main.py                   # Punto de entrada principal
```

## Requisitos Previos

- **Python 3.10+** (con soporte Tkinter)
- **Docker** y **Docker Compose** (`docker compose`)
- Una clave válida de **Google Gemini API** (`GEMINI_API_KEY`)

## Guía de Instalación y Puesta en Marcha

### 1. Configurar variables de entorno (API Key)
Copia `.env.example` a `.env` y coloca tu clave real de Gemini:

```powershell
Copy-Item .env.example .env
```

Edita `.env` y define:
```env
GEMINI_API_KEY=tu_clave_real_de_gemini
```

> **Seguridad:** Nunca subas el archivo `.env` al repositorio. Está excluido en `.gitignore`.

### 2. Crear entorno virtual e instalar dependencias

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

*(En Linux/macOS: `python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt`)*

### 3. Levantar los 5 contenedores Docker

```powershell
docker compose up -d
```

Espera entre **40 y 60 segundos** para que **Apache Cassandra** y **Neo4j** terminen su inicialización. Puedes verificar que los contenedores estén saludables con:

```powershell
docker compose ps
```

Puertos expuestos por defecto:
- **PostgreSQL:** `127.0.0.1:5434` (usuario `admin`, clave `secret`, BD `sandbox`)
- **MySQL:** `127.0.0.1:3307` (usuario `root`, clave `secret`, BD `sandbox`)
- **MongoDB:** `127.0.0.1:27017` (BD `migracion_poliglota`)
- **Apache Cassandra:** `127.0.0.1:9042` (Keyspace `migracion_poliglota`, vía `docker exec cassandra_destino cqlsh`)
- **Neo4j:** Browser `http://localhost:7474` | Bolt `bolt://127.0.0.1:7687` (`neo4j` / `secret123`)

### 4. Ejecutar la interfaz gráfica

```powershell
python main.py
```

## Uso de la Interfaz

1. Carga un archivo de `ejemplos_sql/` (o escribe/pega un script o usa los botones **Demo PostgreSQL** / **Demo MySQL**).
2. Selecciona la cantidad de registros por tabla (`1` a `50`).
3. Opcionalmente presiona **Verificar Docker** para confirmar conectividad de los 5 servicios.
4. Haz clic en **Ejecutar Pipeline Completo** (o avanza fase por fase con la barra de botones individuales).
5. Revisa las pestañas:
   - **1. Consola y Auditoría:** puntajes de detección, patrones encontrados, tablas, PK, FK, orden topológico y conteo real de filas.
   - **2. SQL Original vs Corregido y Resultados:** comparación lado a lado, botón para descargar el `.sql` corregido y resultados de consultas/procedimientos.
   - **3. MongoDB / 4. Apache Cassandra / 5. Neo4j:** justificación de modelado de cada agente y resultados de las consultas equivalentes ejecutadas.

## Pruebas Unitarias

Para ejecutar las pruebas unitarias (sin requerir Docker ni API Key):

```powershell
python -m unittest discover -s tests -v
```
