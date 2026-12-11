// Confirmação antes de ações importantes (publicar, cancelar, remover)
document.querySelectorAll("form[data-confirmar]").forEach(function (form) {
  form.addEventListener("submit", function (e) {
    if (!window.confirm(form.dataset.confirmar)) e.preventDefault();
  });
});

// Envio de relatórios: arrastar e soltar + barra de progresso
(function () {
  var form = document.getElementById("form-lote");
  if (!form) return;
  var area = document.getElementById("area-soltar");
  var campo = document.getElementById("campo-arquivos");
  var texto = document.getElementById("texto-soltar");
  var progresso = document.getElementById("progresso");
  var barra = document.getElementById("progresso-barra");
  var botao = document.getElementById("botao-enviar");

  function atualizarTexto() {
    var n = campo.files.length;
    texto.textContent = n ? n + " arquivo(s) selecionado(s)" : "Arraste os PDFs/ZIP aqui ou clique para escolher";
  }

  ["dragenter", "dragover"].forEach(function (ev) {
    area.addEventListener(ev, function (e) { e.preventDefault(); area.classList.add("ativo"); });
  });
  ["dragleave", "drop"].forEach(function (ev) {
    area.addEventListener(ev, function (e) { e.preventDefault(); area.classList.remove("ativo"); });
  });
  area.addEventListener("drop", function (e) {
    campo.files = e.dataTransfer.files;
    atualizarTexto();
  });
  campo.addEventListener("change", atualizarTexto);

  form.addEventListener("submit", function (e) {
    if (!window.XMLHttpRequest || !window.FormData) return; // envio normal
    e.preventDefault();
    var xhr = new XMLHttpRequest();
    xhr.open("POST", form.action || window.location.href);
    xhr.upload.addEventListener("progress", function (ev) {
      if (ev.lengthComputable) barra.style.width = Math.round((ev.loaded / ev.total) * 100) + "%";
    });
    xhr.addEventListener("load", function () {
      if (xhr.responseURL && xhr.responseURL !== window.location.href) {
        window.location.href = xhr.responseURL; // foi para a prévia do lote
      } else {
        document.open(); document.write(xhr.responseText); document.close();
      }
    });
    xhr.addEventListener("error", function () {
      botao.disabled = false;
      alert("Falha na conexão durante o envio. Tente novamente.");
    });
    botao.disabled = true;
    botao.textContent = "Enviando…";
    progresso.classList.remove("oculto");
    xhr.send(new FormData(form));
  });
})();
