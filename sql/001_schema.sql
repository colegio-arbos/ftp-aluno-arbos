-- FTP Aluno Arbos - esquema para Azure SQL / SQL Server
-- Gerado a partir de app/models.py. Alternativa: `flask --app wsgi init-db`.

CREATE TABLE log_acesso (
	id BIGINT NOT NULL IDENTITY, 
	data_hora DATETIME NOT NULL, 
	usuario NVARCHAR(256) NOT NULL, 
	cgm NVARCHAR(20) NULL, 
	arquivo_id INTEGER NULL, 
	acao NVARCHAR(50) NOT NULL, 
	ip NVARCHAR(64) NULL, 
	detalhe NVARCHAR(500) NULL, 
	PRIMARY KEY (id)
);
GO

CREATE INDEX ix_log_cgm ON log_acesso (cgm);
GO

CREATE INDEX ix_log_data ON log_acesso (data_hora);
GO

CREATE TABLE periodo (
	id INTEGER NOT NULL IDENTITY, 
	ano INTEGER NOT NULL, 
	nome NVARCHAR(100) NOT NULL, 
	ordem INTEGER NOT NULL, 
	ativo BIT NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_periodo_ano_nome UNIQUE (ano, nome)
);
GO

CREATE TABLE tipo_relatorio (
	id INTEGER NOT NULL IDENTITY, 
	nome NVARCHAR(150) NOT NULL, 
	ativo BIT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (nome)
);
GO

CREATE TABLE unidade (
	id INTEGER NOT NULL IDENTITY, 
	nome NVARCHAR(100) NOT NULL, 
	slug NVARCHAR(60) NOT NULL, 
	ativo BIT NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (nome), 
	UNIQUE (slug)
);
GO

CREATE TABLE aluno (
	cgm NVARCHAR(20) NOT NULL, 
	nome NVARCHAR(200) NOT NULL, 
	turma NVARCHAR(100) NULL, 
	unidade_id INTEGER NULL, 
	ativo BIT NOT NULL, 
	atualizado_em DATETIME NOT NULL, 
	PRIMARY KEY (cgm), 
	FOREIGN KEY(unidade_id) REFERENCES unidade (id)
);
GO

CREATE TABLE lote (
	id INTEGER NOT NULL IDENTITY, 
	unidade_id INTEGER NOT NULL, 
	periodo_id INTEGER NOT NULL, 
	tipo_id INTEGER NOT NULL, 
	status NVARCHAR(20) NOT NULL, 
	criado_por NVARCHAR(256) NOT NULL, 
	criado_em DATETIME NOT NULL, 
	publicado_por NVARCHAR(256) NULL, 
	publicado_em DATETIME NULL, 
	erros_json NTEXT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(unidade_id) REFERENCES unidade (id), 
	FOREIGN KEY(periodo_id) REFERENCES periodo (id), 
	FOREIGN KEY(tipo_id) REFERENCES tipo_relatorio (id)
);
GO

CREATE TABLE arquivo (
	id INTEGER NOT NULL IDENTITY, 
	lote_id INTEGER NOT NULL, 
	cgm NVARCHAR(20) NOT NULL, 
	unidade_id INTEGER NOT NULL, 
	periodo_id INTEGER NOT NULL, 
	tipo_id INTEGER NOT NULL, 
	blob_path NVARCHAR(500) NOT NULL, 
	nome_original NVARCHAR(255) NOT NULL, 
	tamanho BIGINT NOT NULL, 
	sha256 NVARCHAR(64) NOT NULL, 
	status NVARCHAR(20) NOT NULL, 
	criado_em DATETIME NOT NULL, 
	publicado_em DATETIME NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(lote_id) REFERENCES lote (id), 
	FOREIGN KEY(cgm) REFERENCES aluno (cgm), 
	FOREIGN KEY(unidade_id) REFERENCES unidade (id), 
	FOREIGN KEY(periodo_id) REFERENCES periodo (id), 
	FOREIGN KEY(tipo_id) REFERENCES tipo_relatorio (id)
);
GO

CREATE INDEX ix_arquivo_cgm_status ON arquivo (cgm, status);
GO

CREATE INDEX ix_arquivo_chave ON arquivo (cgm, unidade_id, periodo_id, tipo_id, status);
GO

INSERT INTO unidade (nome, slug, ativo) VALUES
 (N'Santo André', N'santo-andre', 1),
 (N'São Bernardo do Campo', N'sao-bernardo-do-campo', 1),
 (N'São Caetano do Sul', N'sao-caetano-do-sul', 1);
GO
