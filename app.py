import os
from datetime import datetime
from flask import Flask, render_template, request
from models import db, MypeEmpresa
from routes_finanzas import finanzas_bp


def create_app():
    app = Flask(__name__)

    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'flow-dev-secret-key')

    raw_db_url = os.environ.get('DATABASE_URL', 'sqlite:///flow_local.db')
    if raw_db_url.startswith('postgres://'):
        raw_db_url = raw_db_url.replace('postgres://', 'postgresql://', 1)

    app.config['SQLALCHEMY_DATABASE_URI'] = raw_db_url
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        'pool_pre_ping': True,
        'pool_recycle': 300,
    }

    db.init_app(app)
    app.register_blueprint(finanzas_bp)

    with app.app_context():
        db.create_all()

    @app.context_processor
    def inject_globals():
        empresa = MypeEmpresa.query.first()
        periodo = request.args.get('periodo') or datetime.now().strftime('%Y-%m')
        return {
            'empresa': empresa,
            'periodo_actual': periodo,
        }

    return app


app = create_app()
