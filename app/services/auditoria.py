from flask import current_app, request, session

from ..models import LogAcesso, db


def registrar(
    acao: str,
    *,
    usuario: str | None = None,
    cgm: str | None = None,
    arquivo_id: int | None = None,
    detalhe: str | None = None,
    commit: bool = True,
) -> None:
    """Grava um registro de auditoria (quem fez o quê e quando)."""
    if usuario is None:
        usuario = (session.get("usuario") or {}).get("email", "anonimo")
    try:
        db.session.add(
            LogAcesso(
                usuario=usuario,
                cgm=cgm,
                arquivo_id=arquivo_id,
                acao=acao,
                ip=(request.remote_addr or "")[:64],  # ProxyFix já resolve o X-Forwarded-For
                detalhe=(detalhe or "")[:500] or None,
            )
        )
        if commit:
            db.session.commit()
    except Exception:  # auditoria nunca deve derrubar a requisição
        current_app.logger.exception("Falha ao gravar log de auditoria")
        db.session.rollback()
