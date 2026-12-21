import os
from datetime import timedelta
from flask import Flask, session, g, current_app
from flask_wtf.csrf import CSRFProtect
from importlib import import_module
import mysql.connector

from apps.config import Config
from apps.db import get_db_connection  # Ensure this is used somewhere or remove

# Initialize Flask extensions
csrf = CSRFProtect()

def register_extensions(app):
    """Initialize Flask extensions."""
    csrf.init_app(app)

def register_blueprints(app):
    """Register all blueprints dynamically from the apps module."""
    modules =  ['authentication', 'home', 'products', 'sales', 'customers', 'categories','p_restock','expenses','farms','audit','traffic']

    for module_name in modules:
        module = import_module(f'apps.{module_name}.routes')
        app.register_blueprint(module.blueprint)

def create_app(config_class=Config):
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Set session lifetime
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)

    # Register app components
    register_extensions(app)
    register_blueprints(app)

    @app.before_request
    def before_request():
        """Store user ID from session in the application context."""
        g.user_id = session.get('id')

    @app.context_processor
    def inject_low_stock_count():
        if not session.get('id'):
            return {'low_stock_count': None}

        try:
            with get_db_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT COUNT(*) FROM product_list "
                        "WHERE quantity <= reorder_level"
                    )
                    result = cursor.fetchone()
        except mysql.connector.Error:
            current_app.logger.exception("Unable to load the navigation stock alert.")
            return {'low_stock_count': None}

        return {'low_stock_count': result[0] if result else 0}

    return app