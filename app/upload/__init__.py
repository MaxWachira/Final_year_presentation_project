from flask import Blueprint

upload_bp = Blueprint('upload', __name__, url_prefix="/upload")

from . import views
from .api import api


upload_bp.register_blueprint(views.bp)
upload_bp.register_blueprint(api)

__all__ = ["upload_bp", "api"]