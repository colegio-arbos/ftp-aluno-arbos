from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Unicode,
    UnicodeText,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)


def agora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Unidade(db.Model):
    __tablename__ = "unidade"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(Unicode(100), unique=True)
    slug: Mapped[str] = mapped_column(Unicode(60), unique=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)


class Periodo(db.Model):
    """Período escolhido pela escola (ex.: 1º Trimestre, 2º Bimestre)."""

    __tablename__ = "periodo"
    __table_args__ = (UniqueConstraint("ano", "nome", name="uq_periodo_ano_nome"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ano: Mapped[int] = mapped_column(Integer)
    nome: Mapped[str] = mapped_column(Unicode(100))
    ordem: Mapped[int] = mapped_column(Integer, default=0)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)

    @property
    def descricao(self) -> str:
        return f"{self.nome} / {self.ano}"


class TipoRelatorio(db.Model):
    __tablename__ = "tipo_relatorio"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(Unicode(150), unique=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)


class Aluno(db.Model):
    __tablename__ = "aluno"

    cgm: Mapped[str] = mapped_column(Unicode(20), primary_key=True)
    nome: Mapped[str] = mapped_column(Unicode(200))
    turma: Mapped[str | None] = mapped_column(Unicode(100), nullable=True)
    unidade_id: Mapped[int | None] = mapped_column(
        ForeignKey("unidade.id"), nullable=True
    )
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)

    unidade: Mapped[Unidade | None] = relationship()


class Lote(db.Model):
    """Um envio da secretaria: vários PDFs de uma Unidade + Período + Tipo."""

    __tablename__ = "lote"

    RASCUNHO = "rascunho"
    PUBLICADO = "publicado"
    CANCELADO = "cancelado"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    unidade_id: Mapped[int] = mapped_column(ForeignKey("unidade.id"))
    periodo_id: Mapped[int] = mapped_column(ForeignKey("periodo.id"))
    tipo_id: Mapped[int] = mapped_column(ForeignKey("tipo_relatorio.id"))
    status: Mapped[str] = mapped_column(Unicode(20), default=RASCUNHO)
    criado_por: Mapped[str] = mapped_column(Unicode(256))
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)
    publicado_por: Mapped[str | None] = mapped_column(Unicode(256), nullable=True)
    publicado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Lista (JSON) de arquivos recusados na validação: [{"arquivo":..., "motivo":...}]
    erros_json: Mapped[str | None] = mapped_column(UnicodeText, nullable=True)

    unidade: Mapped[Unidade] = relationship()
    periodo: Mapped[Periodo] = relationship()
    tipo: Mapped[TipoRelatorio] = relationship()
    arquivos: Mapped[list["Arquivo"]] = relationship(
        back_populates="lote", order_by="Arquivo.cgm"
    )


class Arquivo(db.Model):
    __tablename__ = "arquivo"
    __table_args__ = (
        Index("ix_arquivo_cgm_status", "cgm", "status"),
        Index("ix_arquivo_chave", "cgm", "unidade_id", "periodo_id", "tipo_id", "status"),
    )

    PENDENTE = "pendente"  # enviado, aguardando a secretaria publicar
    PUBLICADO = "publicado"  # visível para o responsável
    SUBSTITUIDO = "substituido"  # houve um envio mais novo (fica como histórico)
    DESCARTADO = "descartado"  # lote cancelado antes de publicar
    REMOVIDO = "removido"  # removido manualmente pela secretaria

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lote_id: Mapped[int] = mapped_column(ForeignKey("lote.id"))
    cgm: Mapped[str] = mapped_column(ForeignKey("aluno.cgm"))
    unidade_id: Mapped[int] = mapped_column(ForeignKey("unidade.id"))
    periodo_id: Mapped[int] = mapped_column(ForeignKey("periodo.id"))
    tipo_id: Mapped[int] = mapped_column(ForeignKey("tipo_relatorio.id"))
    blob_path: Mapped[str] = mapped_column(Unicode(500))
    nome_original: Mapped[str] = mapped_column(Unicode(255))
    tamanho: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(Unicode(64))
    status: Mapped[str] = mapped_column(Unicode(20), default=PENDENTE)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)
    publicado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    lote: Mapped[Lote] = relationship(back_populates="arquivos")
    aluno: Mapped[Aluno] = relationship()
    unidade: Mapped[Unidade] = relationship()
    periodo: Mapped[Periodo] = relationship()
    tipo: Mapped[TipoRelatorio] = relationship()


class LogAcesso(db.Model):
    __tablename__ = "log_acesso"
    __table_args__ = (Index("ix_log_data", "data_hora"), Index("ix_log_cgm", "cgm"))

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    data_hora: Mapped[datetime] = mapped_column(DateTime, default=agora)
    usuario: Mapped[str] = mapped_column(Unicode(256))
    cgm: Mapped[str | None] = mapped_column(Unicode(20), nullable=True)
    arquivo_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    acao: Mapped[str] = mapped_column(Unicode(50))
    ip: Mapped[str | None] = mapped_column(Unicode(64), nullable=True)
    detalhe: Mapped[str | None] = mapped_column(Unicode(500), nullable=True)
