from flask import Blueprint

rag_bp = Blueprint("rag", __name__, url_prefix="/rag")

# Bring in RAG core modules for package convenience (no direct routes yet)
from . import context_builder
from . import pipeline
from . import prompt_builder

__all__ = ["rag_bp", "context_builder", "pipeline", "prompt_builder"]
