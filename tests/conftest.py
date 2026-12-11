import io
import zipfile

import pytest

from app import create_app, semear_unidades
from app.models import Periodo, TipoRelatorio, db

PDF = b"%PDF-1.4\n% teste\n%%EOF\n"


@pytest.fixture()
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "teste",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'teste.db'}",
            "LOCAL_STORAGE_DIR": str(tmp_path / "storage"),
            "STORAGE_ACCOUNT_URL": "",
            "WTF_CSRF_ENABLED": False,
            "DEV_LOGIN": True,
            "NO_AZURE_APP_SERVICE": False,
            "SESSION_COOKIE_SECURE": False,
            "ADMIN_EMAILS": [],
        }
    )
    with app.app_context():
        db.create_all()
        semear_unidades()
        db.session.add(Periodo(nome="1º Trimestre", ano=2026, ordem=1))
        db.session.add(TipoRelatorio(nome="Relatório descritivo"))
        db.session.commit()
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, email, admin=False):
    data = {"email": email}
    if admin:
        data["admin"] = "1"
    return client.post("/login/dev", data=data)


def csv_alunos(texto: str) -> dict:
    return {"csv": (io.BytesIO(texto.encode("cp1252")), "alunos.csv")}


def zip_com(arquivos: dict[str, bytes]) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for nome, dados in arquivos.items():
            zf.writestr(nome, dados)
    buf.seek(0)
    return buf
