import io

from app.auth import cgm_do_email
from app.models import Aluno, Arquivo, Lote, db

from .conftest import PDF, csv_alunos, login, zip_com


def test_cgm_do_email():
    assert cgm_do_email("CGM123@arbos.com.br", "arbos.com.br") == "123"
    assert cgm_do_email("cgm4001@ARBOS.COM.BR", "arbos.com.br") == "4001"
    assert cgm_do_email("CGM0123@arbos.com.br", "arbos.com.br") is None  # não começa com 1-4
    assert cgm_do_email("CGM523@arbos.com.br", "arbos.com.br") is None
    assert cgm_do_email("professor@arbos.com.br", "arbos.com.br") is None
    assert cgm_do_email("CGM123@arbos.com.br.evil.com", "arbos.com.br") is None


def test_conta_que_nao_e_aluno_nem_admin_e_recusada(client):
    r = login(client, "professor@arbos.com.br")
    assert r.status_code == 403


def test_area_admin_exige_perfil(client):
    login(client, "CGM123@arbos.com.br")
    assert client.get("/admin/").status_code == 403


def _importar_e_enviar(client, app):
    login(client, "secretaria@arbos.com.br", admin=True)
    r = client.post(
        "/admin/alunos/importar",
        data=csv_alunos("CGM;NOME;TURMA\n123;Maria Conceição;1º Ano B\n456;João Souza;Infantil V\nabc;Erro;X\n"),
        content_type="multipart/form-data",
    )
    assert r.status_code == 200
    with app.app_context():
        assert db.session.get(Aluno, "123").nome == "Maria Conceição"
        assert db.session.get(Aluno, "456") is not None

    pacote = zip_com({"123.pdf": PDF, "pasta/456.pdf": PDF, "3999.pdf": PDF, "999.pdf": PDF, "leia-me.txt": b"x"})
    r = client.post(
        "/admin/lotes/novo",
        data={
            "unidade_id": "1",
            "periodo_id": "1",
            "tipo_id": "1",
            "arquivos": [(pacote, "relatorios.zip"), (io.BytesIO(b"nao e pdf"), "2.pdf")],
        },
        content_type="multipart/form-data",
    )
    assert r.status_code == 302
    lote_id = int(r.headers["Location"].rstrip("/").split("/")[-1])
    return lote_id


def test_fluxo_completo(client, app):
    lote_id = _importar_e_enviar(client, app)

    pagina = client.get(f"/admin/lotes/{lote_id}").get_data(as_text=True)
    assert "CGM 3999 não cadastrado" in pagina
    assert "iniciado por 1, 2, 3 ou 4" in pagina
    assert "leia-me.txt" in pagina
    with app.app_context():
        lote = db.session.get(Lote, lote_id)
        assert sorted(a.cgm for a in lote.arquivos) == ["123", "456"]
        assert all(a.status == Arquivo.PENDENTE for a in lote.arquivos)

    # Antes de publicar, o responsável não vê nada
    pai = app.test_client()
    login(pai, "CGM123@arbos.com.br")
    assert "Ainda não há relatórios" in pai.get("/meus-relatorios").get_data(as_text=True)

    assert client.post(f"/admin/lotes/{lote_id}/publicar").status_code == 302

    pagina = pai.get("/meus-relatorios").get_data(as_text=True)
    assert "Maria Conceição" in pagina and "Baixar PDF" in pagina
    with app.app_context():
        arq_123 = db.session.scalar(db.select(Arquivo).where(Arquivo.cgm == "123"))
        arq_456 = db.session.scalar(db.select(Arquivo).where(Arquivo.cgm == "456"))
        id_123, id_456 = arq_123.id, arq_456.id

    r = pai.get(f"/arquivo/{id_123}")
    assert r.status_code == 200 and r.data == PDF
    assert "attachment" in r.headers["Content-Disposition"]

    # Não consegue baixar o arquivo de outro aluno trocando o ID
    assert pai.get(f"/arquivo/{id_456}").status_code == 404


def test_novo_envio_substitui_o_anterior(client, app):
    lote1 = _importar_e_enviar(client, app)
    client.post(f"/admin/lotes/{lote1}/publicar")

    r = client.post(
        "/admin/lotes/novo",
        data={"unidade_id": "1", "periodo_id": "1", "tipo_id": "1",
              "arquivos": [(io.BytesIO(PDF + b"v2"), "123.pdf")]},
        content_type="multipart/form-data",
    )
    lote2 = int(r.headers["Location"].rstrip("/").split("/")[-1])
    assert "Substituirá" in client.get(f"/admin/lotes/{lote2}").get_data(as_text=True)
    client.post(f"/admin/lotes/{lote2}/publicar")

    with app.app_context():
        status = db.session.scalars(
            db.select(Arquivo.status).where(Arquivo.cgm == "123").order_by(Arquivo.id)
        ).all()
        assert status == [Arquivo.SUBSTITUIDO, Arquivo.PUBLICADO]


def test_cancelar_lote_descarta_arquivos(client, app):
    lote_id = _importar_e_enviar(client, app)
    client.post(f"/admin/lotes/{lote_id}/cancelar")
    with app.app_context():
        lote = db.session.get(Lote, lote_id)
        assert lote.status == Lote.CANCELADO
        assert all(a.status == Arquivo.DESCARTADO for a in lote.arquivos)


def test_csv_layout_totvs_com_cabecalho(client, app):
    login(client, "secretaria@arbos.com.br", admin=True)
    csv = (
        "UNIDADE;CGM;NOME;EMAIL;TURMA\n"
        "SÃO BERNARDO DO CAMPO;2001;Ana Lima;CGM2001@arbos.com.br;2º Ano A\n"
        "Santo Andre;3001;Bruno Alves;cgm3001@arbos.com.br;Infantil IV\n"
        "SCS;4001;Carla Dias;CGM9999@arbos.com.br;1º Ano C\n"
        "Unidade X;1001;Davi Rocha;CGM1001@arbos.com.br;1º Ano A\n"
    )
    r = client.post("/admin/alunos/importar", data=csv_alunos(csv), content_type="multipart/form-data")
    pagina = r.get_data(as_text=True)
    assert "unidade desconhecida &#39;Unidade X&#39;" in pagina
    assert "CGM 4001: e-mail" in pagina  # aviso: e-mail não bate com o CGM
    with app.app_context():
        assert db.session.get(Aluno, "2001").unidade.slug == "sao-bernardo-do-campo"
        assert db.session.get(Aluno, "3001").unidade.slug == "santo-andre"
        assert db.session.get(Aluno, "4001").unidade.slug == "sao-caetano-do-sul"  # importado mesmo com aviso
        assert db.session.get(Aluno, "1001") is None  # unidade desconhecida não importa


def test_csv_sem_cabecalho_layout_totvs(client, app):
    login(client, "secretaria@arbos.com.br", admin=True)
    client.post(
        "/admin/alunos/importar",
        data=csv_alunos("SBC,2001,Ana Lima,CGM2001@arbos.com.br,2º Ano A\n"),
        content_type="multipart/form-data",
    )
    with app.app_context():
        aluno = db.session.get(Aluno, "2001")
        assert aluno.nome == "Ana Lima" and aluno.turma == "2º Ano A"
        assert aluno.unidade.slug == "sao-bernardo-do-campo"
