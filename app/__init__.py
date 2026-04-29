
from flask import Flask, render_template
from config import Config
import logging
from .extensions import db, login_manager, init_extensions, csrf

from app.models.user import User
from app.retrieval.embedder import HybridEmbedder
from app.retrieval.document_processor import DocumentProcessor
from app.models.document import Document
from app.models.conversation import Conversation, Message
from app.models.image import Image
from app.models.embedding import Embedding
from app.storage.cloudinary import cloudinary_storage

logger = logging.getLogger(__name__)  
def create_app(config_class=Config):
    app = Flask(__name__, static_folder='static', template_folder='templates')
    app.config.from_object(config_class)
    init_extensions(app) 
    login_manager.init_app(app)
    cloudinary_storage.init_app(app)
    from app.retrieval.tasks import TaskRunner
    TaskRunner.init_app(app)
    logger.info("TaskRunner initialised in app factory")
    app.extensions['embedder'] = HybridEmbedder()
    app.extensions['document_processor']= DocumentProcessor()

    from app.authentication import auth as auth_bp
    from app.upload.views import bp as upload_views_bp
    from app.upload.api import api as upload_api_bp
    from app.search import search_bp
    from app.maps import bp as maps_bp
    app.register_blueprint(search_bp)

    from app.rag import rag_bp
    app.register_blueprint(rag_bp)

    from app.retrieval import retrieval_bp
    app.register_blueprint(retrieval_bp)
    
    app.register_blueprint(auth_bp)
    app.register_blueprint(upload_views_bp)
    app.register_blueprint(upload_api_bp)
    app.register_blueprint(maps_bp)
    @login_manager.user_loader
    def load_user(user_id: str):
        return db.session.get(User, int(user_id))
 
    @app.route("/")
    def index():
        from flask_login import current_user
        if current_user.is_authenticated:
            if current_user.role == 'admin':
                return render_template("index.html")  # Admin dashboard
            else:
                return render_template("chat.html")   # User chat
        return render_template("index.html")
    
    return app