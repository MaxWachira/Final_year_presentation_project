from flask import Blueprint

retrieval_bp = Blueprint('retrieval', __name__, url_prefix='/retrieval')

# Expose retrieval helpers by importing relative modules
from . import embedder
from . import retriever
from . import store_vectors
from . import document_processor

__all__ = ['retrieval_bp', 'embedder', 'retriever', 'store_vectors',  'document_processor']
