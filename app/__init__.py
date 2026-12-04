from flask import Flask
from flask_login import LoginManager
from flask_migrate import Migrate
from .extensions import db
from config import Config

login_manager = LoginManager()
login_manager.login_view = "auth.login"
migrate = Migrate()

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    from .models import User
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))
    from .routes import register_routes
    register_routes(app)
    with app.app_context():
        db.create_all()  # convenient for first local run; use migrations for deployment
    return app
