# FTP Aluno Arbos

Portal onde os responsáveis baixam os relatórios dos alunos (Infantil, 1º e 2º ano do Fundamental) do Colégio Arbos.

- **Pais/responsáveis** entram com a conta Microsoft 365 do aluno (`CGM123@arbos.com.br`) e veem **somente** os relatórios daquele CGM.
- **Secretaria** envia os PDFs em lote (`123.pdf`, `456.pdf` ou um `.zip`), confere a prévia e publica.

Stack: Python 3.12+ / Flask, HTML + CSS + um pouco de JS, Azure SQL (SQL Server), Azure Blob Storage, login Microsoft Entra ID.

## Como funciona

```
Pai ──► App Service (Flask) ──► login Microsoft (Entra ID). O sistema nunca vê a senha.
              │   token: preferred_username = CGM123@arbos.com.br  →  CGM = 123
              ├──► Azure SQL: aluno, lote, arquivo, log_acesso...
              └──► Blob Storage (container privado): o PDF passa pelo app,
                   só depois de conferir que o arquivo é do CGM logado
```

### Regras de acesso

| Quem | Como é identificado | O que pode |
|---|---|---|
| Responsável | e-mail `CGM<número>@arbos.com.br` (número inicia em 1-4) | ver/baixar relatórios **publicados** daquele CGM |
| Secretaria | App Role `Secretaria` no Entra ID (ou `ADMIN_EMAILS`) | importar alunos, enviar/publicar/cancelar lotes, remover relatórios, ver auditoria |
| Qualquer outra conta | — | acesso negado |

O CGM vem **sempre do token da Microsoft**, nunca da URL. Trocar o ID do arquivo na URL não dá acesso ao relatório de outro aluno (há teste automatizado para isso).

### Organização dos relatórios

Cada envio (lote) é feito para uma combinação de:

- **Unidade**: Santo André, São Bernardo do Campo, São Caetano do Sul
- **Período**: cadastrado pela escola (ex.: "1º Trimestre / 2026", "2º Bimestre / 2026")
- **Tipo de relatório**: cadastrado pela escola (ex.: "Relatório descritivo")

O nome de cada PDF é o CGM do aluno. No storage ele fica em
`{ano}/{unidade}/periodo-{id}/tipo-{id}/{cgm}-{aleatorio}.pdf`.

### Fluxo da secretaria

1. **Cadastros**: criar os períodos e tipos de relatório (uma vez por período).
2. **Alunos**: importar o CSV do TOTVS (`UNIDADE;CGM;NOME;EMAIL;TURMA`). Alunos existentes são atualizados. Linhas com unidade desconhecida são recusadas; e-mail que não corresponde ao CGM gera aviso.
3. **Enviar relatórios**: escolher Unidade + Período + Tipo e arrastar os PDFs ou um ZIP.
4. **Prévia**: o sistema mostra o que foi aceito e o que foi recusado (CGM inválido, CGM não cadastrado, arquivo que não é PDF, CGM repetido) e avisa quando um relatório **substituirá** outro já publicado ou quando a unidade do aluno no cadastro é diferente.
5. **Publicar**: só agora os pais passam a ver. Se preferir, **Cancelar** descarta tudo.

Relatórios substituídos ou removidos ficam no histórico; nada é apagado depois de publicado.

### Auditoria (LGPD)

A tabela `log_acesso` registra logins, logins negados, downloads, tentativas de download negadas e as ações da secretaria. A tela do aluno no painel mostra os últimos acessos.

## Rodando localmente

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements-dev.txt
```

```bash
cp .env.example .env   # ajuste DEV_LOGIN=1 e SESSION_COOKIE_SECURE=0 para testar sem Microsoft
```

```bash
set -a; source .env; set +a; flask --app wsgi init-db
```

```bash
flask --app wsgi run --debug
```

Sem as variáveis do Azure, o app usa SQLite (`ftp_aluno_dev.db`) e grava os PDFs na pasta `local_storage/`. Com `DEV_LOGIN=1` aparece um login de teste na tela inicial. Ele é bloqueado automaticamente dentro do Azure App Service.

Testes:

```bash
pytest -q
```

## Estrutura

```
app/
  __init__.py        create_app, cabeçalhos de segurança, comando init-db
  config.py          configuração via variáveis de ambiente
  models.py          tabelas (Unidade, Periodo, TipoRelatorio, Aluno, Lote, Arquivo, LogAcesso)
  auth.py            login Microsoft (MSAL), regra e-mail → CGM, decorators
  main.py            área do responsável (lista e download)
  admin.py           área da secretaria
  storage.py         Blob Storage (produção) / pasta local (dev)
  services/
    alunos.py        importação do CSV do TOTVS
    lotes.py         envio em lote, prévia, publicação, cancelamento
    auditoria.py     log de acessos
  templates/, static/
sql/001_schema.sql   script do banco para SQL Server/Azure SQL
docs/AZURE.md        passo a passo para criar os recursos no Azure
tests/               testes automatizados (pytest)
```

## Implantação no Azure

Veja **[docs/AZURE.md](docs/AZURE.md)**.
