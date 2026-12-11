import secrets

import click
from flask import Flask, render_template
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Config
from .models import Unidade, db

csrf = CSRFProtect()

UNIDADES_PADRAO = [
    ("Santo André", "santo-andre"),
    ("São Bernardo do Campo", "sao-bernardo-do-campo"),
    ("São Caetano do Sul", "sao-caetano-do-sul"),
]


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)

    if not app.config.get("SECRET_KEY"):
        if app.config["NO_AZURE_APP_SERVICE"]:
            raise RuntimeError("Defina SECRET_KEY nas configurações do App Service.")
        app.config["SECRET_KEY"] = secrets.token_hex(32)
    if app.config["DEV_LOGIN"] and app.config["NO_AZURE_APP_SERVICE"]:
        app.logger.warning("DEV_LOGIN ignorado: rodando no Azure App Service.")

    # O App Service termina o HTTPS num proxy: confia nos cabeçalhos X-Forwarded-*
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    csrf.init_app(app)

    from . import admin, auth, main

    app.register_blueprint(auth.bp)
    app.register_blueprint(main.bp)
    app.register_blueprint(admin.bp)

    @app.context_processor
    def _contexto():
        return {"usuario": auth.usuario_atual()}

    @app.after_request
    def _cabecalhos_seguranca(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "form-action 'self' https://login.microsoftonline.com; frame-ancestors 'none'",
        )
        if not app.debug:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resp

    @app.errorhandler(403)
    def _proibido(_e):
        return render_template("erro.html", titulo="Acesso negado",
                               mensagem="Você não tem permissão para acessar esta página."), 403

    @app.errorhandler(404)
    def _nao_encontrado(_e):
        return render_template("erro.html", titulo="Não encontrado",
                               mensagem="O conteúdo solicitado não existe ou não está disponível."), 404

    @app.errorhandler(413)
    def _grande(_e):
        return render_template("erro.html", titulo="Envio muito grande",
                               mensagem="Divida os arquivos em envios menores."), 413

    @app.cli.command("init-db")
    def init_db():
        """Cria as tabelas (se não existirem) e cadastra as unidades."""
        db.create_all()
        semear_unidades()
        click.echo("Banco inicializado.")

    return app


def semear_unidades() -> None:
    for nome, slug in UNIDADES_PADRAO:
        if not db.session.scalar(db.select(Unidade).where(Unidade.slug == slug)):
            db.session.add(Unidade(nome=nome, slug=slug, ativo=True))
    db.session.commit()
