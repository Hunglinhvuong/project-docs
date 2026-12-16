import os

from flask import Flask

from config import APP_SECRET_KEY
from database.db import initialize_database
from routes.project_routes import main


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.config['SECRET_KEY'] = os.environ.get('APP_SECRET_KEY', APP_SECRET_KEY)
    initialize_database()
    app.register_blueprint(main)
    return app


if __name__ == '__main__':
    app = create_app()
    app.run(debug=False, host='127.0.0.1', port=5000)
