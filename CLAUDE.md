# Regras do projeto FTP Aluno Arbos

## Fluxo de trabalho (Git)

- O Claude **só cria a Pull Request**. Quem faz o merge para o `main` é o responsável pelo projeto. Nunca fazer push ou merge direto no `main`.
- Cada PR tem um branch com nome descritivo da fase/assunto, no formato `faseN-descricao-curta`.
  Exemplos: `fase1-estrutura-inicial`, `fase2-tela-login`.
- Descrição da PR em português, explicando o que mudou e o que precisa ser rodado manualmente.

## Scripts do Azure e do SQL

- **Todos os scripts (Azure CLI, Portal, SQL) são executados pelo responsável do projeto, nunca pelo Claude.**
- O Claude entrega os scripts como arquivos no repositório (`sql/` para banco, `docs/` para Azure) e explica na PR o que rodar e em que ordem.
- Scripts SQL novos são numerados e incrementais (`sql/002_...sql`, `sql/003_...sql`); um script já entregue não é alterado depois de rodado.

## Convenções

- Idioma do código de domínio, telas e mensagens: português.
- Testes com `pytest -q` precisam passar antes de abrir a PR.
- O CGM do aluno vem sempre do login Microsoft (e-mail `CGM<n>@arbos.com.br`), nunca de parâmetros da URL.
