"""Armazenamento dos PDFs.

- Produção: Azure Blob Storage (container privado), autenticado com Managed
  Identity via DefaultAzureCredential: nenhuma chave fica no código.
- Desenvolvimento: pasta local.
"""

from pathlib import Path

from flask import current_app


class LocalStorage:
    def __init__(self, raiz: str):
        self.raiz = Path(raiz).resolve()
        self.raiz.mkdir(parents=True, exist_ok=True)

    def _caminho(self, blob_path: str) -> Path:
        destino = (self.raiz / blob_path).resolve()
        if self.raiz not in destino.parents:
            raise ValueError("Caminho inválido")
        return destino

    def salvar(self, blob_path: str, dados: bytes) -> None:
        destino = self._caminho(blob_path)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(dados)

    def ler(self, blob_path: str) -> bytes:
        return self._caminho(blob_path).read_bytes()

    def excluir(self, blob_path: str) -> None:
        self._caminho(blob_path).unlink(missing_ok=True)


class AzureBlobStorage:
    def __init__(self, account_url: str, container: str):
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient

        servico = BlobServiceClient(account_url, credential=DefaultAzureCredential())
        self.container = servico.get_container_client(container)

    def salvar(self, blob_path: str, dados: bytes) -> None:
        from azure.storage.blob import ContentSettings

        self.container.upload_blob(
            blob_path,
            dados,
            overwrite=False,
            content_settings=ContentSettings(content_type="application/pdf"),
        )

    def ler(self, blob_path: str) -> bytes:
        return self.container.download_blob(blob_path).readall()

    def excluir(self, blob_path: str) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            self.container.delete_blob(blob_path)
        except ResourceNotFoundError:
            pass


def get_storage():
    app = current_app
    if "storage" not in app.extensions:
        if app.config.get("STORAGE_ACCOUNT_URL"):
            app.extensions["storage"] = AzureBlobStorage(
                app.config["STORAGE_ACCOUNT_URL"], app.config["STORAGE_CONTAINER"]
            )
        else:
            app.extensions["storage"] = LocalStorage(app.config["LOCAL_STORAGE_DIR"])
    return app.extensions["storage"]
