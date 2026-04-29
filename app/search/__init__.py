from flask import Blueprint

search_bp = Blueprint('search', __name__, url_prefix='/search')

from .api import api
from .views import views_bp

search_bp.register_blueprint(api)
search_bp.register_blueprint(views_bp)
