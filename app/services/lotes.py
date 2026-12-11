"""Envio em lote dos relatórios (123.pdf, 456.pdf ou um .zip com eles).

Fluxo:
1. criar_lote(): valida cada arquivo, grava os válidos no storage como
   PENDENTES e guarda a lista de recusados. Nada fica visível aos pais.
2. A secretaria confere a prévia.
3. publicar_lote(): os pendentes passam a PUBLICADO e eventuais relatórios
   anteriores do mesmo aluno/unidade/período/tipo viram SUBSTITUIDO.
   ou cancelar_lote(): os arquivos pendentes são apagados.
"""

import hashlib
import json
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from flask import current_app
from werkzeug.datastructures import FileStorage

from ..models import Aluno, Arquivo, Lote, Periodo, TipoRelatorio, Unidade, agora, db
from ..storage import get_storage
from .alunos import cgm_valido


@dataclass
class PdfRecebido:
    nome: str
    dados: bytes


class LoteInvalido(Exception):
    pass


def _nome_base(nome: str) -> str:
    # Remove pastas (inclusive "C:\\pasta\\123.pdf" vindo do Windows)
    return PurePosixPath(nome.replace("\\", "/")).name


def extrair_pdfs(arquivos: list[FileStorage]) -> tuple[list[PdfRecebido], list[dict]]:
    """Lê PDFs avulsos e PDFs de dentro de arquivos .zip."""
    cfg = current_app.config
    max_pdf = cfg["MAX_PDF_MB"] * 1024 * 1024
    max_zip = cfg["MAX_ZIP_DESCOMPACTADO_MB"] * 1024 * 1024

    pdfs: list[PdfRecebido] = []
    erros: list[dict] = []

    for arq in arquivos:
        nome = _nome_base(arq.filename or "")
        if not nome:
            continue
        extensao = nome.lower().rsplit(".", 1)[-1] if "." in nome else ""

        if extensao == "pdf":
            dados = arq.read(max_pdf + 1)
            if len(dados) > max_pdf:
                erros.append({"arquivo": nome, "motivo": f"Maior que {cfg['MAX_PDF_MB']} MB"})
            else:
                pdfs.append(PdfRecebido(nome, dados))

        elif extensao == "zip":
            try:
                with zipfile.ZipFile(arq.stream) as zf:
                    total = 0
                    for info in zf.infolist():
                        interno = _nome_base(info.filename)
                        if info.is_dir() or not interno or interno.startswith(".") or "__MACOSX" in info.filename:
                            continue
                        rotulo = f"{nome} › {interno}"
                        if not interno.lower().endswith(".pdf"):
                            erros.append({"arquivo": rotulo, "motivo": "Não é PDF"})
                            continue
                        if info.file_size > max_pdf:
                            erros.append({"arquivo": rotulo, "motivo": f"Maior que {cfg['MAX_PDF_MB']} MB"})
                            continue
                        total += info.file_size
                        if total > max_zip:
                            raise LoteInvalido(
                                f"O ZIP {nome} descompactado passa de {cfg['MAX_ZIP_DESCOMPACTADO_MB']} MB."
                            )
                        with zf.open(info) as f:
                            dados = f.read(max_pdf + 1)
                        if len(dados) > max_pdf:
                            erros.append({"arquivo": rotulo, "motivo": f"Maior que {cfg['MAX_PDF_MB']} MB"})
                            continue
                        pdfs.append(PdfRecebido(interno, dados))
            except zipfile.BadZipFile:
                erros.append({"arquivo": nome, "motivo": "ZIP corrompido ou inválido"})
        else:
            erros.append({"arquivo": nome, "motivo": "Envie apenas arquivos .pdf ou .zip"})

    return pdfs, erros


def criar_lote(
    arquivos: list[FileStorage],
    unidade: Unidade,
    periodo: Periodo,
    tipo: TipoRelatorio,
    criado_por: str,
) -> Lote:
    pdfs, erros = extrair_pdfs(arquivos)
    if not pdfs and not erros:
        raise LoteInvalido("Nenhum arquivo foi enviado.")

    storage = get_storage()
    lote = Lote(
        unidade_id=unidade.id,
        periodo_id=periodo.id,
        tipo_id=tipo.id,
        criado_por=criado_por,
        status=Lote.RASCUNHO,
    )
    db.session.add(lote)
    db.session.flush()  # gera lote.id

    vistos: set[str] = set()
    gravados: list[str] = []
    try:
        for pdf in pdfs:
            cgm = pdf.nome[: -len(".pdf")].strip()
            if not cgm_valido(cgm):
                erros.append({"arquivo": pdf.nome, "motivo": "Nome deve ser o CGM (número iniciado por 1, 2, 3 ou 4), ex.: 123.pdf"})
                continue
            if cgm in vistos:
                erros.append({"arquivo": pdf.nome, "motivo": f"CGM {cgm} repetido neste envio"})
                continue
            if not pdf.dados.startswith(b"%PDF-"):
                erros.append({"arquivo": pdf.nome, "motivo": "Conteúdo não é um PDF válido"})
                continue
            aluno = db.session.get(Aluno, cgm)
            if aluno is None:
                erros.append({"arquivo": pdf.nome, "motivo": f"CGM {cgm} não cadastrado (importe o CSV de alunos)"})
                continue
            vistos.add(cgm)

            blob_path = (
                f"{periodo.ano}/{unidade.slug}/periodo-{periodo.id}/tipo-{tipo.id}/"
                f"{cgm}-{uuid.uuid4().hex[:12]}.pdf"
            )
            storage.salvar(blob_path, pdf.dados)
            gravados.append(blob_path)
            db.session.add(
                Arquivo(
                    lote_id=lote.id,
                    cgm=cgm,
                    unidade_id=unidade.id,
                    periodo_id=periodo.id,
                    tipo_id=tipo.id,
                    blob_path=blob_path,
                    nome_original=pdf.nome[:255],
                    tamanho=len(pdf.dados),
                    sha256=hashlib.sha256(pdf.dados).hexdigest(),
                    status=Arquivo.PENDENTE,
                )
            )

        lote.erros_json = json.dumps(erros, ensure_ascii=False) if erros else None
        db.session.commit()
    except Exception:
        db.session.rollback()
        for caminho in gravados:
            storage.excluir(caminho)
        raise
    return lote


def erros_do_lote(lote: Lote) -> list[dict]:
    return json.loads(lote.erros_json) if lote.erros_json else []


def _publicado_atual(arq: Arquivo) -> Arquivo | None:
    return db.session.scalar(
        db.select(Arquivo).where(
            Arquivo.cgm == arq.cgm,
            Arquivo.unidade_id == arq.unidade_id,
            Arquivo.periodo_id == arq.periodo_id,
            Arquivo.tipo_id == arq.tipo_id,
            Arquivo.status == Arquivo.PUBLICADO,
            Arquivo.id != arq.id,
        )
    )


def previa(lote: Lote) -> list[dict]:
    """Linhas da prévia com avisos (substituição, unidade diferente do cadastro)."""
    linhas = []
    for arq in lote.arquivos:
        avisos = []
        if arq.status == Arquivo.PENDENTE and _publicado_atual(arq):
            avisos.append("Substituirá o relatório já publicado")
        if arq.aluno.unidade_id and arq.aluno.unidade_id != lote.unidade_id:
            avisos.append(
                f"No cadastro, o aluno é da unidade {arq.aluno.unidade.nome}"
            )
        if not arq.aluno.ativo:
            avisos.append("Aluno inativo no cadastro")
        linhas.append({"arquivo": arq, "avisos": avisos})
    return linhas


def publicar_lote(lote: Lote, usuario: str) -> int:
    if lote.status != Lote.RASCUNHO:
        raise LoteInvalido("Este lote não está em rascunho.")
    momento = agora()
    total = 0
    for arq in lote.arquivos:
        if arq.status != Arquivo.PENDENTE:
            continue
        anterior = _publicado_atual(arq)
        if anterior:
            anterior.status = Arquivo.SUBSTITUIDO
        arq.status = Arquivo.PUBLICADO
        arq.publicado_em = momento
        total += 1
    lote.status = Lote.PUBLICADO
    lote.publicado_por = usuario
    lote.publicado_em = momento
    db.session.commit()
    return total


def cancelar_lote(lote: Lote) -> None:
    if lote.status != Lote.RASCUNHO:
        raise LoteInvalido("Só é possível cancelar lotes em rascunho.")
    storage = get_storage()
    for arq in lote.arquivos:
        if arq.status == Arquivo.PENDENTE:
            storage.excluir(arq.blob_path)
            arq.status = Arquivo.DESCARTADO
    lote.status = Lote.CANCELADO
    db.session.commit()
