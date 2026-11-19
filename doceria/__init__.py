"""Doceria: controle de caixa, receitas e materiais para quem faz bolos e doces."""
import logging
import os
from datetime import timedelta

from flask import Flask, g, session

from . import db, security
from .utils import check_csrf, csrf_token, load_icons, register_filters

try:  # lê o arquivo .env, se existir (DATABASE_URL do Supabase, SECRET_KEY...)
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


DEV_SECRET = "troque-esta-chave-em-producao"


def create_app(test_config=None):
    on_vercel = bool(os.environ.get("VERCEL"))
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", DEV_SECRET),
        DATABASE=os.environ.get("DATABASE_PATH", os.path.join(app.instance_path, "doceria.sqlite")),
        DATABASE_URL=os.environ.get("DATABASE_URL") or None,
        # Na Vercel cada acesso é uma função curta: sem pool de conexões
        ALLOW_REGISTRATION=os.environ.get("ALLOW_REGISTRATION") == "1",
        DB_POOL=os.environ.get("DB_POOL", "0" if on_vercel else "1") == "1",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "1" if on_vercel else "0") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=14),  # depois de 14 dias sem usar, pede a senha de novo
        MAX_CONTENT_LENGTH=1_000_000,                   # recusa envios com mais de 1 MB
    )
    if test_config:
        app.config.update(test_config)
    if app.config["SESSION_COOKIE_SECURE"]:
        app.config["SESSION_COOKIE_NAME"] = "__Host-session"  # o navegador só aceita este cookie via HTTPS e sem domínio
    if not app.config.get("TESTING"):
        if on_vercel and not app.config["DATABASE_URL"]:
            raise RuntimeError("Configure DATABASE_URL nas variáveis de ambiente da Vercel (Settings → Environment Variables).")
        if app.config["SECRET_KEY"] == DEV_SECRET and (on_vercel or app.config["DATABASE_URL"]):
            raise RuntimeError("Configure SECRET_KEY (uma sequência longa e aleatória) nas variáveis de ambiente.")
        if app.config["SECRET_KEY"] != DEV_SECRET and len(app.config["SECRET_KEY"]) < 32:
            logging.getLogger(__name__).warning("SECRET_KEY curta: use pelo menos 32 caracteres aleatórios.")

    load_icons(app)
    db.init_app(app)
    register_filters(app)
    security.init_app(app)

    from . import auth, caixa, compras, ingredientes, main, receitas, relatorios, vendas

    for bp in (auth, main, ingredientes, compras, receitas, vendas, caixa, relatorios):
        app.register_blueprint(bp.bp)

    @app.before_request
    def load_user():
        check_csrf()
        user_id = session.get("user_id")
        g.user = None
        if user_id is not None:
            from .auth import password_fingerprint

            user = db.get_db().execute(
                "SELECT id, name, email, business_name, password_hash FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            # a sessão só vale enquanto a senha for a mesma de quando entrou (trocar a senha desconecta os outros aparelhos)
            if user is not None and session.get("pwv") == password_fingerprint(user.pop("password_hash")):
                g.user = user
            else:
                session.clear()

    app.jinja_env.globals["csrf_token"] = csrf_token

    from .seed import seed_demo_command

    app.cli.add_command(seed_demo_command)
    return app
