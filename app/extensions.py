from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_bcrypt import Bcrypt
from flask_wtf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
bcrypt = Bcrypt()
csrf = CSRFProtect()
__all__ = ['db', 'login_manager']
login_manager.login_view = "auth.login"
login_manager.login_message = "Please log in to access this page."
login_manager.login_message_category = "info"

login_manager.remember_cookie_duration = 3600000  

def init_extensions(app):
    db.init_app(app)
    login_manager.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    @login_manager.user_loader
    def load_user(user_id):
        # Safety check for None or invalid user_id
        if user_id is None:
            return None
        try:
            from app.models.user import User
            return User.query.get(int(user_id))
        except (ValueError, TypeError):
            return None