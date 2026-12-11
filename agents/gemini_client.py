"""Cliente seguro para la API de Gemini sin credenciales en código fuente."""

import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from config.settings import GEMINI_API_KEY, MODELO_GEMINI

MODELOS_RESPALDO: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
]


def _es_error_transitorio(exc: Exception) -> bool:
    texto = str(exc).upper()
    return any(tok in texto for tok in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "DEADLINE"))


def _llamar_con_respaldo(client: Any, contents: str, config: Optional[Any] = None) -> Any:
    """Ejecuta generate_content reintentando y alternando modelo si hay picos 503/429."""
    candidatos = [MODELO_GEMINI] + [m for m in MODELOS_RESPALDO if m != MODELO_GEMINI]
    ultimo_error: Optional[Exception] = None

    for idx, modelo in enumerate(candidatos):
        for pausa in (0.0, 1.5):
            if pausa > 0:
                time.sleep(pausa)
            try:
                kwargs: Dict[str, Any] = {"model": modelo, "contents": contents}
                if config is not None:
                    kwargs["config"] = config
                return client.models.generate_content(**kwargs)
            except Exception as exc:
                ultimo_error = exc
                if not _es_error_transitorio(exc):
                    raise
        if idx < len(candidatos) - 1:
            time.sleep(0.5)

    assert ultimo_error is not None
    raise ultimo_error


def obtener_cliente_gemini():
    """Inicializa el cliente google-genai leyendo GEMINI_API_KEY desde entorno/.env."""
    api_key = os.getenv("GEMINI_API_KEY") or GEMINI_API_KEY
    if not api_key or api_key == "AIzaSyTuClaveRealAqui":
        raise RuntimeError(
            "Falta configurar GEMINI_API_KEY real en el archivo .env o variables de entorno."
        )
    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError(
            "Falta la librería 'google-genai'. Ejecuta: pip install -r requirements.txt"
        ) from exc
    return genai.Client(api_key=api_key)


def verificar_conexion_gemini() -> Tuple[bool, str]:
    """Valida que GEMINI_API_KEY funcione contra el modelo configurado."""
    try:
        client = obtener_cliente_gemini()
        resp = _llamar_con_respaldo(client, "Responde únicamente OK.")
        texto = (resp.text or "").strip()
        return True, f"Gemini API ({MODELO_GEMINI}) respondió correctamente: {texto[:40]}"
    except Exception as exc:
        return False, f"Gemini API error: {exc}"


def limpiar_bloques_codigo(texto: str) -> str:
    """Extrae el contenido interno si Gemini devuelve bloques ```sql o ```json."""
    match = re.search(r"```(?:\w+)?\s*(.*?)```", texto, re.IGNORECASE | re.DOTALL)
    return match.group(1).strip() if match else texto.strip()


def generar_texto_gemini(client: Any, prompt: str) -> str:
    """Solicita una respuesta de texto a Gemini con respaldo automático ante errores 503/429."""
    resp = _llamar_con_respaldo(client, prompt)
    return resp.text or ""


def generar_json_gemini(client: Any, prompt: str) -> Dict[str, Any]:
    """Solicita una respuesta JSON estructurada a Gemini y la parsea de forma segura."""
    from google.genai import types

    resp = _llamar_con_respaldo(
        client,
        prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    crudo = limpiar_bloques_codigo(resp.text or "{}")
    return json.loads(crudo)
