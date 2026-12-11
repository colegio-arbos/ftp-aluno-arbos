"""Importação do CSV de alunos exportado do TOTVS.

Layout padrão: UNIDADE; CGM; NOME; EMAIL; TURMA
"""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field

from flask import current_app

from ..models import Aluno, Unidade, agora, db

CGM_RE = re.compile(r"^[1-4]\d{0,14}$")

# Ordem usada quando o arquivo vem sem cabeçalho (layout do TOTVS)
ORDEM_SEM_CABECALHO = {"unidade": 0, "cgm": 1, "nome": 2, "email": 3, "turma": 4}

# Siglas aceitas na coluna UNIDADE, além do nome completo
SIGLAS_UNIDADE = {
    "sa": "santo-andre",
    "sbc": "sao-bernardo-do-campo",
    "scs": "sao-caetano-do-sul",
}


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
    # Linhas importadas, mas que merecem atenção (ex.: e-mail diferente do CGM)
    avisos: list[tuple[int, str]] = field(default_factory=list)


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
    "email": {"email", "e-mail", "email aluno", "e-mail aluno"},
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


def _indice_unidades() -> dict[str, Unidade]:
    """Aceita o nome completo (com ou sem acento), o slug ou a sigla."""
    indice: dict[str, Unidade] = {}
    por_slug = {}
    for u in db.session.scalars(db.select(Unidade)):
        indice[normalizar(u.nome)] = u
        indice[u.slug] = u
        indice[normalizar(u.slug.replace("-", " "))] = u
        por_slug[u.slug] = u
    for sigla, slug in SIGLAS_UNIDADE.items():
        if slug in por_slug:
            indice[sigla] = por_slug[slug]
    return indice


def importar_csv(conteudo: bytes, unidade_padrao: Unidade | None = None) -> ResultadoImportacao:
    """Insere/atualiza alunos a partir do CSV do TOTVS.

    Com cabeçalho, as colunas podem estar em qualquer ordem. Sem cabeçalho,
    a ordem é UNIDADE, CGM, NOME, EMAIL, TURMA. Separador ; , ou TAB.
    `unidade_padrao` só é usada quando a linha não informa unidade.
    """
    # Import aqui para evitar import circular (auth -> services)
    from ..auth import cgm_do_email

    dominio = current_app.config["EMAIL_DOMAIN"]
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
        mapa = ORDEM_SEM_CABECALHO
        inicio = 0

    unidades = _indice_unidades()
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

        nome_unidade = col("unidade")
        if nome_unidade:
            unidade = unidades.get(normalizar(nome_unidade))
            if unidade is None:
                resultado.erros.append((numero, f"CGM {cgm}: unidade desconhecida '{nome_unidade}'"))
                continue
        else:
            unidade = unidade_padrao

        # O login usa o e-mail para descobrir o CGM. Se o e-mail do TOTVS não
        # bater com o CGM, o responsável não verá os relatórios deste aluno.
        email = col("email")
        if email and cgm_do_email(email, dominio) != cgm:
            resultado.avisos.append(
                (numero, f"CGM {cgm}: e-mail '{email}' não corresponde a CGM{cgm}@{dominio}. "
                         "O responsável não verá os relatórios até o e-mail ser corrigido.")
            )
        vistos.add(cgm)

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
