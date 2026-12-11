# Implantação no Azure

Recursos usados (todos na mesma região, ex.: Brazil South):

| Recurso | Uso |
|---|---|
| App Service (Linux, Python 3.12), plano B1 ou superior | roda o Flask |
| Azure SQL Database | cadastro, lotes, arquivos, auditoria |
| Storage Account + container `relatorios` (privado) | PDFs |
| App Registration (Entra ID) | login Microsoft |
| Key Vault (recomendado) | guardar `AZURE_CLIENT_SECRET` e `SECRET_KEY` |

O app acessa o **SQL** e o **Storage** com a **Managed Identity** do App Service: não há senha nem chave de storage em lugar nenhum.

Os comandos abaixo usam a Azure CLI (`az`). Troque os nomes de exemplo.

## 1. Variáveis

```bash
RG=rg-ftp-aluno-arbos
LOC=brazilsouth
APP=ftp-aluno-arbos
PLANO=plan-ftp-aluno-arbos
SQLSRV=sql-ftp-aluno-arbos
SQLDB=ftpaluno
STG=stftpalunoarbos
```

## 2. Grupo de recursos, Storage e container privado

```bash
az group create -n $RG -l $LOC
```

```bash
az storage account create -n $STG -g $RG -l $LOC --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 --allow-blob-public-access false --allow-shared-key-access false
```

```bash
az storage container create --account-name $STG -n relatorios --auth-mode login
```

Recomendado: ative **soft delete** de blobs (ex.: 30 dias) e o **Microsoft Defender for Storage**.

## 3. Azure SQL

```bash
az sql server create -n $SQLSRV -g $RG -l $LOC --enable-ad-only-auth --external-admin-principal-type User --external-admin-name "<seu-email-admin>" --external-admin-sid "<object-id-do-seu-usuario>"
```

```bash
az sql db create -g $RG -s $SQLSRV -n $SQLDB --service-objective Basic
```

```bash
az sql server firewall-rule create -g $RG -s $SQLSRV -n AllowAzure --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0
```

Rode o script `sql/001_schema.sql` no banco (Portal → Query editor, Azure Data Studio ou SSMS).

## 4. App Service com Managed Identity

```bash
az appservice plan create -n $PLANO -g $RG -l $LOC --is-linux --sku B1
```

```bash
az webapp create -n $APP -g $RG -p $PLANO --runtime "PYTHON:3.12"
```

```bash
az webapp identity assign -n $APP -g $RG
```

```bash
az webapp config set -n $APP -g $RG --startup-file "gunicorn --bind=0.0.0.0 --timeout 600 --workers 2 wsgi:app" --https-only true --min-tls-version 1.2
```

### Permissões da Managed Identity

Storage (ler/gravar blobs):

```bash
PRINCIPAL=$(az webapp identity show -n $APP -g $RG --query principalId -o tsv)
```

```bash
az role assignment create --assignee $PRINCIPAL --role "Storage Blob Data Contributor" --scope $(az storage account show -n $STG -g $RG --query id -o tsv)
```

SQL: conectado no banco `ftpaluno` como administrador Entra, execute:

```sql
CREATE USER [ftp-aluno-arbos] FROM EXTERNAL PROVIDER;   -- nome do App Service
ALTER ROLE db_datareader ADD MEMBER [ftp-aluno-arbos];
ALTER ROLE db_datawriter ADD MEMBER [ftp-aluno-arbos];
```

## 5. App Registration (login Microsoft)

No Portal: **Microsoft Entra ID → App registrations → New registration**

1. Nome: `FTP Aluno Arbos`. Tipo de conta: **Accounts in this organizational directory only** (single tenant).
2. Redirect URI (Web): `https://<APP>.azurewebsites.net/auth/callback` (e depois o domínio próprio, se houver).
3. **Certificates & secrets → New client secret**. Guarde o valor (vai para o Key Vault).
4. **App roles → Create app role**: Display name `Secretaria`, Value `Secretaria`, Allowed member types `Users/Groups`.
5. **Enterprise applications → FTP Aluno Arbos → Users and groups**: atribua o papel **Secretaria** às pessoas (ou a um grupo) da secretaria/coordenação.
6. Anote o **Application (client) ID** e o **Directory (tenant) ID**.

> Os alunos não precisam de atribuição. Qualquer conta `CGM...@arbos.com.br` do tenant consegue entrar e vê só os próprios relatórios. Se quiserem restringir ainda mais, ative *Assignment required* e atribua um grupo com todos os alunos.

## 6. Configurações do App Service

```bash
az webapp config appsettings set -n $APP -g $RG --settings AZURE_TENANT_ID="<tenant-id>" AZURE_CLIENT_ID="<client-id>" AZURE_CLIENT_SECRET="@Microsoft.KeyVault(SecretUri=https://<cofre>.vault.azure.net/secrets/ftp-client-secret/)" SECRET_KEY="@Microsoft.KeyVault(SecretUri=https://<cofre>.vault.azure.net/secrets/ftp-secret-key/)" AZURE_SQL_SERVER="$SQLSRV.database.windows.net" AZURE_SQL_DATABASE="$SQLDB" STORAGE_ACCOUNT_URL="https://$STG.blob.core.windows.net" STORAGE_CONTAINER="relatorios" EMAIL_DOMAIN="arbos.com.br" ADMIN_ROLE="Secretaria" SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

(Para usar referências do Key Vault, dê à Managed Identity o papel **Key Vault Secrets User** no cofre.)

## 7. Deploy

Via GitHub Actions (Deployment Center do App Service → GitHub → este repositório) ou manualmente:

```bash
az webapp up -n $APP -g $RG --runtime "PYTHON:3.12"
```

## 8. Checklist pós-implantação

- [ ] Login com uma conta `CGM...@arbos.com.br` de teste mostra só os relatórios daquele CGM
- [ ] Login de professor (sem papel) é recusado
- [ ] Usuário com papel Secretaria vê o painel
- [ ] Container `relatorios` sem acesso público (abrir a URL do blob direto dá erro)
- [ ] `DEV_LOGIN` **não** está definido no App Service
- [ ] Alertas/backup do Azure SQL configurados (o backup automático já vem ativado)
