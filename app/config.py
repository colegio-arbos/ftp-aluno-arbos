import os
from datetime import timedelta
from urllib.parse import quote_plus


def _bool(nome: str, padrao: bool = False) -> bool:
    valor = os.environ.get(nome)
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "yes", "on"}


def _montar_database_url() -> str:
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]

    servidor = os.environ.get("AZURE_SQL_SERVER")
    banco = os.environ.get("AZURE_SQL_DATABASE")
    if servidor and banco:
        # Managed Identity do App Service: sem usuário/senha na connection string.
        odbc = (
            "Driver={ODBC Driver 18 for SQL Server};"
            f"Server=tcp:{servidor},1433;"
            f"Database={banco};"
            "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"
            "Authentication=ActiveDirectoryMsi;"
        )
        return "mssql+pyodbc:///?odbc_connect=" + quote_plus(odbc)

    return "sqlite:///ftp_aluno_dev.db"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")

    SQLALCHEMY_DATABASE_URI = _montar_database_url()
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Entra ID
    AZURE_TENANT_ID = os.environ.get("AZURE_TENANT_ID", "")
    AZURE_CLIENT_ID = os.environ.get("AZURE_CLIENT_ID", "")
    AZURE_CLIENT_SECRET = os.environ.get("AZURE_CLIENT_SECRET", "")
    REDIRECT_URI = os.environ.get("REDIRECT_URI", "")

    EMAIL_DOMAIN = os.environ.get("EMAIL_DOMAIN", "arbos.com.br")
    ADMIN_ROLE = os.environ.get("ADMIN_ROLE", "Secretaria")
    ADMIN_EMAILS = [
        e.strip().lower()
        for e in os.environ.get("ADMIN_EMAILS", "").split(",")
        if e.strip()
    ]

    # Storage
    STORAGE_ACCOUNT_URL = os.environ.get("STORAGE_ACCOUNT_URL", "")
    STORAGE_CONTAINER = os.environ.get("STORAGE_CONTAINER", "relatorios")
    LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "local_storage")

    # Limites de upload
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_MB", "300")) * 1024 * 1024
    MAX_PDF_MB = int(os.environ.get("MAX_PDF_MB", "25"))
    MAX_ZIP_DESCOMPACTADO_MB = int(os.environ.get("MAX_ZIP_DESCOMPACTADO_MB", "1024"))

    # Sessão / cookies
    PERMANENT_SESSION_LIFETIME = timedelta(hours=1)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)

    DEV_LOGIN = _bool("DEV_LOGIN", False)

    # Rodando dentro do Azure App Service?
    NO_AZURE_APP_SERVICE = bool(os.environ.get("WEBSITE_SITE_NAME"))
