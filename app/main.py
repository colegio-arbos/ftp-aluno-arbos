"""Área do responsável: lista e download dos relatórios do aluno logado."""

import re
import unicodedata

from flask import Blueprint, Response, abort, redirect, render_template, url_for

from .auth import login_obrigatorio, usuario_atual
from .models import Aluno, Arquivo, Periodo, db
from .services.auditoria import registrar
from .storage import get_storage

bp = Blueprint("main", __name__)


@bp.get("/")
def inicio():
    u = usuario_atual()
    if not u:
        return redirect(url_for("auth.login"))
    if u.get("is_admin"):
        return redirect(url_for("admin.painel"))
    return redirect(url_for("main.meus_relatorios"))


@bp.get("/meus-relatorios")
@login_obrigatorio
def meus_relatorios():
    u = usuario_atual()
    cgm = u.get("cgm")
    if not cgm:
        abort(403)
    aluno = db.session.get(Aluno, cgm)
    arquivos = db.session.scalars(
        db.select(Arquivo)
        .join(Periodo, Arquivo.periodo_id == Periodo.id)
        .where(Arquivo.cgm == cgm, Arquivo.status == Arquivo.PUBLICADO)
        .order_by(Periodo.ano.desc(), Periodo.ordem.desc(), Arquivo.publicado_em.desc())
    ).all()
    return render_template("aluno/relatorios.html", aluno=aluno, cgm=cgm, arquivos=arquivos)


def nome_download(arq: Arquivo) -> str:
    base = f"Relatorio {arq.tipo.nome} {arq.periodo.nome} {arq.periodo.ano} CGM{arq.cgm}"
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_")
    return f"{base}.pdf"


def enviar_pdf(arq: Arquivo) -> Response:
    dados = get_storage().ler(arq.blob_path)
    return Response(
        dados,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{nome_download(arq)}"',
            "Cache-Control": "no-store",
        },
    )


@bp.get("/arquivo/<int:arquivo_id>")
@login_obrigatorio
def baixar(arquivo_id: int):
    u = usuario_atual()
    arq = db.session.get(Arquivo, arquivo_id)
    # O CGM vem SEMPRE da sessão (token Microsoft), nunca da URL.
    if (
        arq is None
        or not u.get("cgm")
        or arq.cgm != u["cgm"]
        or arq.status != Arquivo.PUBLICADO
    ):
        registrar("download_negado", cgm=u.get("cgm"), arquivo_id=arquivo_id)
        abort(404)
    registrar("download", cgm=arq.cgm, arquivo_id=arq.id)
    return enviar_pdf(arq)
