"""Área da secretaria: envio em lote, alunos, períodos e tipos de relatório."""

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import func, or_

from .auth import admin_obrigatorio, usuario_atual
from .main import enviar_pdf
from .models import Aluno, Arquivo, LogAcesso, Lote, Periodo, TipoRelatorio, Unidade, db
from .services import lotes as svc_lotes
from .services.alunos import importar_csv
from .services.auditoria import registrar

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _email() -> str:
    return usuario_atual()["email"]


def _ativos(modelo, *ordem):
    return db.session.scalars(db.select(modelo).where(modelo.ativo.is_(True)).order_by(*ordem)).all()


# ---------------------------------------------------------------------------
# Painel e lotes
# ---------------------------------------------------------------------------

@bp.get("/")
@admin_obrigatorio
def painel():
    lotes = db.session.scalars(db.select(Lote).order_by(Lote.criado_em.desc()).limit(30)).all()
    totais = {
        "alunos": db.session.scalar(db.select(func.count()).select_from(Aluno).where(Aluno.ativo.is_(True))),
        "publicados": db.session.scalar(
            db.select(func.count()).select_from(Arquivo).where(Arquivo.status == Arquivo.PUBLICADO)
        ),
        "rascunhos": db.session.scalar(
            db.select(func.count()).select_from(Lote).where(Lote.status == Lote.RASCUNHO)
        ),
    }
    contagem = dict(
        db.session.execute(
            db.select(Arquivo.lote_id, func.count())
            .where(Arquivo.lote_id.in_([l.id for l in lotes] or [0]))
            .group_by(Arquivo.lote_id)
        ).all()
    )
    return render_template("admin/painel.html", lotes=lotes, totais=totais, contagem=contagem)


@bp.route("/lotes/novo", methods=["GET", "POST"])
@admin_obrigatorio
def novo_lote():
    unidades = _ativos(Unidade, Unidade.nome)
    periodos = _ativos(Periodo, Periodo.ano.desc(), Periodo.ordem)
    tipos = _ativos(TipoRelatorio, TipoRelatorio.nome)

    if request.method == "POST":
        unidade = db.session.get(Unidade, request.form.get("unidade_id", type=int) or 0)
        periodo = db.session.get(Periodo, request.form.get("periodo_id", type=int) or 0)
        tipo = db.session.get(TipoRelatorio, request.form.get("tipo_id", type=int) or 0)
        arquivos = request.files.getlist("arquivos")
        if not (unidade and periodo and tipo):
            flash("Selecione unidade, período e tipo de relatório.", "erro")
        elif not any(a.filename for a in arquivos):
            flash("Selecione os arquivos PDF ou um ZIP.", "erro")
        else:
            try:
                lote = svc_lotes.criar_lote(arquivos, unidade, periodo, tipo, _email())
            except svc_lotes.LoteInvalido as e:
                flash(str(e), "erro")
            else:
                registrar("lote_criado", detalhe=f"lote {lote.id}")
                return redirect(url_for("admin.ver_lote", lote_id=lote.id))

    return render_template(
        "admin/lote_novo.html", unidades=unidades, periodos=periodos, tipos=tipos
    )


def _lote_ou_404(lote_id: int) -> Lote:
    lote = db.session.get(Lote, lote_id)
    if lote is None:
        abort(404)
    return lote


@bp.get("/lotes/<int:lote_id>")
@admin_obrigatorio
def ver_lote(lote_id: int):
    lote = _lote_ou_404(lote_id)
    return render_template(
        "admin/lote_ver.html",
        lote=lote,
        linhas=svc_lotes.previa(lote),
        erros=svc_lotes.erros_do_lote(lote),
    )


@bp.post("/lotes/<int:lote_id>/publicar")
@admin_obrigatorio
def publicar_lote(lote_id: int):
    lote = _lote_ou_404(lote_id)
    try:
        total = svc_lotes.publicar_lote(lote, _email())
    except svc_lotes.LoteInvalido as e:
        flash(str(e), "erro")
    else:
        registrar("lote_publicado", detalhe=f"lote {lote.id}: {total} arquivos")
        flash(f"Lote publicado: {total} relatório(s) disponível(is) para os responsáveis.", "ok")
    return redirect(url_for("admin.ver_lote", lote_id=lote.id))


@bp.post("/lotes/<int:lote_id>/cancelar")
@admin_obrigatorio
def cancelar_lote(lote_id: int):
    lote = _lote_ou_404(lote_id)
    try:
        svc_lotes.cancelar_lote(lote)
    except svc_lotes.LoteInvalido as e:
        flash(str(e), "erro")
    else:
        registrar("lote_cancelado", detalhe=f"lote {lote.id}")
        flash("Lote cancelado e arquivos descartados.", "ok")
    return redirect(url_for("admin.painel"))


# ---------------------------------------------------------------------------
# Arquivos
# ---------------------------------------------------------------------------

@bp.get("/arquivos/<int:arquivo_id>")
@admin_obrigatorio
def baixar_arquivo(arquivo_id: int):
    arq = db.session.get(Arquivo, arquivo_id)
    if arq is None or arq.status == Arquivo.DESCARTADO:
        abort(404)
    registrar("download_admin", cgm=arq.cgm, arquivo_id=arq.id)
    return enviar_pdf(arq)


@bp.post("/arquivos/<int:arquivo_id>/remover")
@admin_obrigatorio
def remover_arquivo(arquivo_id: int):
    arq = db.session.get(Arquivo, arquivo_id)
    if arq is None or arq.status != Arquivo.PUBLICADO:
        abort(404)
    arq.status = Arquivo.REMOVIDO
    db.session.commit()
    registrar("arquivo_removido", cgm=arq.cgm, arquivo_id=arq.id)
    flash("Relatório removido da área do responsável.", "ok")
    return redirect(url_for("admin.ver_aluno", cgm=arq.cgm))


# ---------------------------------------------------------------------------
# Alunos
# ---------------------------------------------------------------------------

@bp.get("/alunos")
@admin_obrigatorio
def alunos():
    busca = request.args.get("q", "").strip()
    consulta = db.select(Aluno).order_by(Aluno.nome)
    if busca:
        consulta = consulta.where(
            or_(Aluno.cgm == busca, Aluno.nome.ilike(f"%{busca}%"), Aluno.turma.ilike(f"%{busca}%"))
        )
    lista = db.session.scalars(consulta.limit(200)).all()
    return render_template(
        "admin/alunos.html", alunos=lista, busca=busca, unidades=_ativos(Unidade, Unidade.nome)
    )


@bp.post("/alunos/importar")
@admin_obrigatorio
def importar_alunos():
    arquivo = request.files.get("csv")
    if not arquivo or not arquivo.filename:
        flash("Selecione o arquivo CSV.", "erro")
        return redirect(url_for("admin.alunos"))
    unidade = None
    if request.form.get("unidade_id"):
        unidade = db.session.get(Unidade, request.form.get("unidade_id", type=int))
    resultado = importar_csv(arquivo.read(), unidade)
    registrar(
        "alunos_importados",
        detalhe=f"novos={resultado.novos} atualizados={resultado.atualizados} erros={len(resultado.erros)}",
    )
    return render_template("admin/importacao_resultado.html", r=resultado)


@bp.get("/alunos/<cgm>")
@admin_obrigatorio
def ver_aluno(cgm: str):
    aluno = db.session.get(Aluno, cgm)
    if aluno is None:
        abort(404)
    arquivos = db.session.scalars(
        db.select(Arquivo)
        .where(Arquivo.cgm == cgm, Arquivo.status != Arquivo.DESCARTADO)
        .order_by(Arquivo.criado_em.desc())
    ).all()
    acessos = db.session.scalars(
        db.select(LogAcesso)
        .where(LogAcesso.cgm == cgm)
        .order_by(LogAcesso.data_hora.desc())
        .limit(50)
    ).all()
    return render_template("admin/aluno_ver.html", aluno=aluno, arquivos=arquivos, acessos=acessos)


# ---------------------------------------------------------------------------
# Cadastros: unidades, períodos e tipos
# ---------------------------------------------------------------------------

@bp.get("/cadastros")
@admin_obrigatorio
def cadastros():
    return render_template(
        "admin/cadastros.html",
        unidades=db.session.scalars(db.select(Unidade).order_by(Unidade.nome)).all(),
        periodos=db.session.scalars(db.select(Periodo).order_by(Periodo.ano.desc(), Periodo.ordem)).all(),
        tipos=db.session.scalars(db.select(TipoRelatorio).order_by(TipoRelatorio.nome)).all(),
    )


@bp.post("/cadastros/periodo")
@admin_obrigatorio
def criar_periodo():
    nome = request.form.get("nome", "").strip()
    ano = request.form.get("ano", type=int)
    ordem = request.form.get("ordem", type=int) or 0
    if not nome or not ano:
        flash("Informe nome e ano do período.", "erro")
    elif db.session.scalar(db.select(Periodo).where(Periodo.ano == ano, Periodo.nome == nome)):
        flash("Esse período já existe.", "erro")
    else:
        db.session.add(Periodo(nome=nome, ano=ano, ordem=ordem, ativo=True))
        db.session.commit()
        flash(f"Período '{nome} / {ano}' criado.", "ok")
    return redirect(url_for("admin.cadastros"))


@bp.post("/cadastros/tipo")
@admin_obrigatorio
def criar_tipo():
    nome = request.form.get("nome", "").strip()
    if not nome:
        flash("Informe o nome do tipo de relatório.", "erro")
    elif db.session.scalar(db.select(TipoRelatorio).where(TipoRelatorio.nome == nome)):
        flash("Esse tipo já existe.", "erro")
    else:
        db.session.add(TipoRelatorio(nome=nome, ativo=True))
        db.session.commit()
        flash(f"Tipo '{nome}' criado.", "ok")
    return redirect(url_for("admin.cadastros"))


@bp.post("/cadastros/<tipo>/<int:item_id>/alternar")
@admin_obrigatorio
def alternar_ativo(tipo: str, item_id: int):
    modelo = {"unidade": Unidade, "periodo": Periodo, "tipo": TipoRelatorio}.get(tipo)
    item = db.session.get(modelo, item_id) if modelo else None
    if item is None:
        abort(404)
    item.ativo = not item.ativo
    db.session.commit()
    return redirect(url_for("admin.cadastros"))
