"""Login com Microsoft Entra ID (OpenID Connect, fluxo Authorization Code + PKCE).

A senha é digitada somente na página da Microsoft; o sistema recebe um token
com o e-mail do usuário. Do e-mail CGM123@arbos.com.br extraímos o CGM 123.
"""

import re
from functools import wraps

import msal
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .services.auditoria import registrar

bp = Blueprint("auth", __name__)

SCOPES: list[str] = []  # openid/profile/email são incluídos automaticamente pelo MSAL


# ---------------------------------------------------------------------------
# Regras de identidade
# ---------------------------------------------------------------------------

def cgm_do_email(email: str, dominio: str) -> str | None:
    """CGM123@arbos.com.br -> '123'. Retorna None se o e-mail não for de aluno.

    CGMs sempre começam com 1, 2, 3 ou 4 (sem zero à esquerda).
    """
    padrao = rf"^cgm([1-4]\d{{0,14}})@{re.escape(dominio)}$"
    m = re.match(padrao, (email or "").strip(), flags=re.IGNORECASE)
    return m.group(1) if m else None


def montar_usuario(claims: dict) -> dict:
    cfg = current_app.config
    email = (
        claims.get("preferred_username") or claims.get("email") or claims.get("upn") or ""
    ).strip().lower()
    roles = claims.get("roles") or []
    is_admin = cfg["ADMIN_ROLE"] in roles or email in cfg["ADMIN_EMAILS"]
    return {
        "email": email,
        "nome": claims.get("name") or email,
        "oid": claims.get("oid"),
        "cgm": cgm_do_email(email, cfg["EMAIL_DOMAIN"]),
        "is_admin": is_admin,
    }


def usuario_atual() -> dict | None:
    return session.get("usuario")


def iniciar_sessao(usuario: dict) -> None:
    session.clear()
    session.permanent = True
    session["usuario"] = usuario
    registrar("login", usuario=usuario["email"], cgm=usuario["cgm"])


# ---------------------------------------------------------------------------
# Decorators
# ---------------------------------------------------------------------------

def login_obrigatorio(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not usuario_atual():
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapper


def admin_obrigatorio(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        u = usuario_atual()
        if not u:
            return redirect(url_for("auth.login"))
        if not u.get("is_admin"):
            abort(403)
        return view(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# MSAL
# ---------------------------------------------------------------------------

def _msal_app() -> msal.ConfidentialClientApplication:
    cfg = current_app.config
    return msal.ConfidentialClientApplication(
        cfg["AZURE_CLIENT_ID"],
        authority=f"https://login.microsoftonline.com/{cfg['AZURE_TENANT_ID']}",
        client_credential=cfg["AZURE_CLIENT_SECRET"],
    )


def _redirect_uri() -> str:
    return current_app.config["REDIRECT_URI"] or url_for("auth.callback", _external=True)


def dev_login_habilitado() -> bool:
    cfg = current_app.config
    return cfg["DEV_LOGIN"] and not cfg["NO_AZURE_APP_SERVICE"]


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------

@bp.get("/login")
def login():
    if usuario_atual():
        return redirect(url_for("main.inicio"))
    return render_template("auth/login.html", dev_login=dev_login_habilitado())


@bp.get("/login/microsoft")
def login_microsoft():
    fluxo = _msal_app().initiate_auth_code_flow(
        SCOPES, redirect_uri=_redirect_uri(), prompt="select_account"
    )
    session["auth_flow"] = fluxo
    return redirect(fluxo["auth_uri"])


@bp.get("/auth/callback")
def callback():
    fluxo = session.pop("auth_flow", None)
    if not fluxo:
        flash("Sessão de login expirada. Tente novamente.", "erro")
        return redirect(url_for("auth.login"))

    resultado = _msal_app().acquire_token_by_auth_code_flow(fluxo, request.args)
    if "error" in resultado:
        current_app.logger.warning("Falha no login: %s", resultado.get("error_description"))
        flash("Não foi possível entrar com a conta Microsoft.", "erro")
        return redirect(url_for("auth.login"))

    usuario = montar_usuario(resultado.get("id_token_claims", {}))
    if not usuario["cgm"] and not usuario["is_admin"]:
        registrar("login_negado", usuario=usuario["email"])
        return render_template("auth/sem_acesso.html", email=usuario["email"]), 403

    iniciar_sessao(usuario)
    return redirect(url_for("main.inicio"))


@bp.post("/login/dev")
def login_dev():
    """Login falso para desenvolvimento local (desabilitado no Azure)."""
    if not dev_login_habilitado():
        abort(404)
    email = request.form.get("email", "").strip().lower()
    claims = {"preferred_username": email, "name": email}
    if request.form.get("admin"):
        claims["roles"] = [current_app.config["ADMIN_ROLE"]]
    usuario = montar_usuario(claims)
    if not usuario["cgm"] and not usuario["is_admin"]:
        return render_template("auth/sem_acesso.html", email=email), 403
    iniciar_sessao(usuario)
    return redirect(url_for("main.inicio"))


@bp.get("/logout")
def logout():
    session.clear()
    cfg = current_app.config
    if cfg["AZURE_TENANT_ID"] and not dev_login_habilitado():
        destino = url_for("auth.login", _external=True)
        return redirect(
            f"https://login.microsoftonline.com/{cfg['AZURE_TENANT_ID']}"
            f"/oauth2/v2.0/logout?post_logout_redirect_uri={destino}"
        )
    return redirect(url_for("auth.login"))
