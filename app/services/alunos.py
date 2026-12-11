"""Importação do CSV de alunos exportado do TOTVS (CGM, nome, turma)."""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field

from ..models import Aluno, Unidade, agora, db

CGM_RE = re.compile(r"^[1-4]\d{0,14}$")


def normalizar(texto: str) -> str:
    """Remove acentos, espaços extras e deixa minúsculo."""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def cgm_valido(cgm: str) -> bool:
    return bool(CGM_RE.match(cgm or ""))


@dataclass
class ResultadoImportacao:
    novos: int = 0
    atualizados: int = 0
    sem_alteracao: int = 0
    erros: list[tuple[int, str]] = field(default_factory=list)


def _decodificar(conteudo: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return conteudo.decode(encoding)
        except UnicodeDecodeError:
            continue
    return conteudo.decode("latin-1")


def _detectar_delimitador(texto: str) -> str:
    amostra = texto[:4096]
    try:
        return csv.Sniffer().sniff(amostra, delimiters=";,\t|").delimiter
    except csv.Error:
        return ";"


COLUNAS = {
    "cgm": {"cgm", "matricula", "ra", "codigo", "cod aluno", "codigo aluno"},
    "nome": {"nome", "nome aluno", "aluno", "nome do aluno"},
    "turma": {"turma", "classe", "serie", "nome turma"},
    "unidade": {"unidade", "filial", "coligada", "nome filial"},
}


def _mapear_cabecalho(linha: list[str]) -> dict[str, int] | None:
    mapa: dict[str, int] = {}
    for i, valor in enumerate(linha):
        chave = normalizar(valor)
        for coluna, nomes in COLUNAS.items():
            if chave in nomes and coluna not in mapa:
                mapa[coluna] = i
    if "cgm" in mapa and "nome" in mapa:
        return mapa
    return None


def importar_csv(conteudo: bytes, unidade_padrao: Unidade | None = None) -> ResultadoImportacao:
    """Insere/atualiza alunos a partir do CSV.

    Aceita cabeçalho (CGM;NOME;TURMA[;UNIDADE]) em qualquer ordem, ou um arquivo
    sem cabeçalho na ordem CGM, nome, turma. Separador ; , ou TAB.
    """
    texto = _decodificar(conteudo)
    leitor = csv.reader(io.StringIO(texto), delimiter=_detectar_delimitador(texto))
    linhas = list(leitor)
    resultado = ResultadoImportacao()
    if not linhas:
        resultado.erros.append((0, "Arquivo vazio"))
        return resultado

    mapa = _mapear_cabecalho(linhas[0])
    inicio = 1
    if mapa is None:
        mapa = {"cgm": 0, "nome": 1, "turma": 2}
        inicio = 0

    unidades = {normalizar(u.nome): u for u in db.session.scalars(db.select(Unidade))}
    vistos: set[str] = set()

    for numero, linha in enumerate(linhas[inicio:], start=inicio + 1):
        if not any(c.strip() for c in linha):
            continue

        def col(nome: str) -> str:
            idx = mapa.get(nome)
            return linha[idx].strip() if idx is not None and idx < len(linha) else ""

        cgm = col("cgm")
        nome = col("nome")
        turma = col("turma") or None
        if not cgm_valido(cgm):
            resultado.erros.append((numero, f"CGM inválido: '{cgm}'"))
            continue
        if not nome:
            resultado.erros.append((numero, f"CGM {cgm} sem nome"))
            continue
        if cgm in vistos:
            resultado.erros.append((numero, f"CGM {cgm} repetido no arquivo"))
            continue
        vistos.add(cgm)

        unidade = unidade_padrao
        nome_unidade = col("unidade")
        if nome_unidade:
            unidade = unidades.get(normalizar(nome_unidade), unidade_padrao)

        aluno = db.session.get(Aluno, cgm)
        if aluno is None:
            db.session.add(
                Aluno(
                    cgm=cgm,
                    nome=nome,
                    turma=turma,
                    unidade_id=unidade.id if unidade else None,
                    ativo=True,
                )
            )
            resultado.novos += 1
            continue

        novo_unidade_id = unidade.id if unidade else aluno.unidade_id
        if (aluno.nome, aluno.turma, aluno.unidade_id, aluno.ativo) == (
            nome,
            turma,
            novo_unidade_id,
            True,
        ):
            resultado.sem_alteracao += 1
            continue
        aluno.nome = nome
        aluno.turma = turma
        aluno.unidade_id = novo_unidade_id
        aluno.ativo = True
        aluno.atualizado_em = agora()
        resultado.atualizados += 1

    db.session.commit()
    return resultado
