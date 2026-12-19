"""
Testes automáticos.  Executar:  python -m unittest discover -s tests -v
(O teste que lê o QR Code usa opencv-python-headless, se instalado; caso contrário é pulado.)
"""
import io
import json
import os
import re
import tempfile
import unittest
import zipfile
from contextlib import closing

_tmp = tempfile.TemporaryDirectory()
os.environ.update(DATA_DIR=_tmp.name, ADMIN_PASSWORD="senha-teste", SECRET_KEY="x",
                  BASE_URL="https://clima.exemplo.com", SEED_EXEMPLOS="1")

import estados  # noqa: E402
from app import app  # noqa: E402

# Estados FICTÍCIOS, usados apenas nos testes. Os estados reais virão do PDF oficial.
ESTADOS_TESTE = [
    {"codigo": "teste-a", "nome": "Estado Teste A", "descricao": "", "cor": "#16a34a"},
    {"codigo": "teste-b", "nome": "Estado Teste B", "descricao": "Desc B", "cor": "#dc2626"},
]


class Base(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.c = app.test_client()

    def csrf(self):
        self.c.get("/login")
        with self.c.session_transaction() as s:
            return s["csrf_token"]

    def login(self):
        t = self.csrf()
        r = self.c.post("/login", data={"senha": "senha-teste", "csrf_token": t})
        self.assertEqual(r.status_code, 302)
        with self.c.session_transaction() as s:
            return s["csrf_token"]

    def criar(self, t, nome, codigo, **extra):
        dados = {"nome": nome, "codigo": codigo, "localizacao": "Andar X", "csrf_token": t, **extra}
        return self.c.post("/admin/novo", data=dados)

    def token_de(self, codigo):
        from database import conectar
        with closing(conectar(app.config["DATABASE_PATH"])) as conn:
            return conn.execute("SELECT id, token FROM aparelhos WHERE codigo=?", (codigo,)).fetchone()


class TestSistema(Base):
    def test_painel_exige_login(self):
        r = self.c.get("/admin")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.headers["Location"])
        for rota in ("/admin/etiquetas.pdf", "/admin/1/qr.png", "/admin/backup.json"):
            self.assertEqual(self.c.get(rota).status_code, 302, rota)

    def test_senha_errada(self):
        t = self.csrf()
        r = self.c.post("/login", data={"senha": "errada", "csrf_token": t})
        self.assertIn("Senha incorreta", r.get_data(as_text=True))

    def test_csrf_obrigatorio(self):
        self.login()
        r = self.c.post("/admin/novo", data={"nome": "X", "codigo": "X"})
        self.assertEqual(r.status_code, 400)

    def test_exemplos_criados(self):
        self.login()
        html = self.c.get("/admin").get_data(as_text=True)
        for nome in ("AR-CONDICIONADO 001", "SALA 02", "RECEPÇÃO", "DIRETORIA"):
            self.assertIn(nome, html)

    def test_cadastro_edicao_exclusao(self):
        t = self.login()
        r = self.criar(t, "SALA TESTE", "tst-01")
        self.assertEqual(r.status_code, 302)
        a = self.token_de("TST-01")  # código salvo em maiúsculas
        self.assertIsNotNone(a)
        # duplicado
        r = self.criar(t, "Outro", "TST-01")
        self.assertIn("Já existe", r.get_data(as_text=True))
        # edição mantém o token (QR impresso continua válido)
        r = self.c.post(f"/admin/{a['id']}", data={"nome": "SALA RENOMEADA", "codigo": "TST-01B",
                                                  "localizacao": "", "observacao": "", "estado": "",
                                                  "csrf_token": t})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.token_de("TST-01B")["token"], a["token"])
        pub = self.c.get(f"/a/{a['token']}").get_data(as_text=True)
        self.assertIn("SALA RENOMEADA", pub)
        # exclusão
        self.c.post(f"/admin/{a['id']}/excluir", data={"csrf_token": t})
        self.assertEqual(self.c.get(f"/a/{a['token']}").status_code, 404)

    def test_pagina_publica_sem_login(self):
        a = self.token_de("AC-005")
        r = self.c.get(f"/a/{a['token']}")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("RECEPÇÃO", html)
        self.assertIn("AC-005", html)
        self.assertIn("Estado não definido", html)  # lista de estados ainda pendente
        self.assertIn("Última atualização", html)
        self.assertNotIn("DIRETORIA", html)  # só o aparelho do QR
        self.assertEqual(self.c.get("/a/token-inexistente").status_code, 404)

    def test_pesquisa(self):
        self.login()
        html = self.c.get("/admin?q=diretoria").get_data(as_text=True)
        self.assertIn("DIRETORIA", html)
        self.assertNotIn("RECEPÇÃO", html.split('class="lista"')[1].split("Backup")[0])

    def test_downloads(self):
        self.login()
        a = self.token_de("AC-001")
        r = self.c.get(f"/admin/{a['id']}/etiqueta.png?baixar=1")
        self.assertEqual(r.mimetype, "image/png")
        self.assertIn("attachment", r.headers["Content-Disposition"])
        r = self.c.get("/admin/etiquetas.pdf")
        self.assertEqual(r.mimetype, "application/pdf")
        self.assertTrue(r.data.startswith(b"%PDF"))
        r = self.c.get("/admin/etiquetas.zip")
        nomes = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
        self.assertGreaterEqual(len(nomes), 6)
        self.assertEqual(self.c.get(f"/admin/etiquetas/imprimir?ids={a['id']}").status_code, 200)

    def test_qr_aponta_para_aparelho_correto(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("opencv não instalado")
        self.login()
        det = cv2.QRCodeDetector()
        for codigo in ("AC-001", "AC-006"):
            a = self.token_de(codigo)
            for rota in (f"/admin/{a['id']}/qr.png", f"/admin/{a['id']}/etiqueta.png"):
                png = self.c.get(rota).data
                img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
                texto, *_ = det.detectAndDecode(img)
                self.assertEqual(texto, f"https://clima.exemplo.com/a/{a['token']}", rota)
                # a URL decodificada abre o aparelho certo
                caminho = texto.replace("https://clima.exemplo.com", "")
                self.assertIn(codigo, self.c.get(caminho).get_data(as_text=True))

    def test_backup_ida_e_volta(self):
        t = self.login()
        dados = json.loads(self.c.get("/admin/backup.json").data)
        n = len(dados["aparelhos"])
        arq = (io.BytesIO(json.dumps(dados).encode()), "b.json")
        r = self.c.post("/admin/backup", data={"arquivo": arq, "csrf_token": t},
                        content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(f"{n} aparelho(s)", r.get_data(as_text=True))


class TestEstados(Base):
    """Verifica o fluxo de estados com uma lista fictícia (só para teste)."""

    def setUp(self):
        super().setUp()
        self._orig = estados.ESTADOS[:]
        estados.ESTADOS[:] = ESTADOS_TESTE

    def tearDown(self):
        estados.ESTADOS[:] = self._orig

    def test_atualizar_estado_persiste(self):
        t = self.login()
        a = self.token_de("AC-002")
        r = self.c.post(f"/admin/{a['id']}/estado",
                        data={"estado": "teste-b", "observacao": "obs 1", "csrf_token": t})
        self.assertEqual(r.status_code, 302)
        # persistido no banco (nova conexão)
        from database import conectar
        with closing(conectar(app.config["DATABASE_PATH"])) as conn:
            row = conn.execute("SELECT estado FROM aparelhos WHERE id=?", (a["id"],)).fetchone()
            hist = conn.execute("SELECT COUNT(*) FROM historico WHERE aparelho_id=?", (a["id"],)).fetchone()[0]
        self.assertEqual(row["estado"], "teste-b")
        self.assertGreaterEqual(hist, 1)
        # aparece na página pública, com a cor do estado
        html = self.c.get(f"/a/{a['token']}").get_data(as_text=True)
        self.assertIn("Estado Teste B", html)
        self.assertIn("Desc B", html)
        self.assertIn("#dc2626", html)
        # filtro pelo estado
        lista = self.c.get("/admin?estado=teste-b").get_data(as_text=True).split('class="lista"')[1]
        self.assertIn("AR-CONDICIONADO 002", lista)
        self.assertNotIn("DIRETORIA", lista)

    def test_estado_invalido_recusado(self):
        t = self.login()
        a = self.token_de("AC-003")
        r = self.c.post(f"/admin/{a['id']}/estado", data={"estado": "inventado", "csrf_token": t},
                        follow_redirects=True)
        self.assertIn("Selecione um estado válido", r.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
