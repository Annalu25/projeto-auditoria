"""Configurações centrais do sistema de análise de documentos."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()

# Modelo e parâmetros fixos (não editáveis pelo usuário na interface)
MODELO_FIXO: str = "gemini-3.1-flash-lite"
TEMPERATURA_PADRAO: float = 0.1
TOP_K_PADRAO: int = 40
TOP_P_PADRAO: float = 0.90
TIMEOUT_REQUISICAO: int = 300


def obter_pasta_downloads() -> Path:
    """Mantida por compatibilidade com módulos existentes."""
    pasta_downloads = Path.home() / "Downloads"
    pasta_downloads.mkdir(parents=True, exist_ok=True)
    return pasta_downloads