"""
Testes automáticos.

    python -m unittest discover -s tests -v                      # SQLite
    TEST_DATABASE_URL=postgresql://... python -m unittest ...    # PostgreSQL (APAGA as tabelas do banco informado!)

O teste que lê o QR Code usa opencv-python-headless, se instalado; caso contrário é pulado.
"""
import io
import json
import os
import re
import tempfile
import unittest
import zipfile

_tmp = tempfile.TemporaryDirectory()
os.environ.update(DATA_DIR=_tmp.name, ADMIN_PASSWORD="senha-teste", SECRET_KEY="x",
                  BASE_URL="https://clima.exemplo.com", SEED_INVENTARIO="1")

if os.environ.get("TEST_DATABASE_URL"):
    import psycopg

    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as _c:
        _c.execute("DROP TABLE IF EXISTS historico, aparelhos")
else:
    os.environ.pop("DATABASE_URL", None)

import estados  # noqa: E402
from app import app  # noqa: E402
from database import get_db  # noqa: E402


def consulta(sql, params=()):
    with app.app_context():
        return get_db().execute(sql, params).fetchall()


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
        linhas = consulta("SELECT id, token FROM aparelhos WHERE codigo=?", (codigo,))
        return linhas[0] if linhas else None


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

    def test_inventario_carregado(self):
        total = consulta("SELECT COUNT(*) AS n FROM aparelhos")[0]["n"]
        unid = {r["unidade"]: r["n"] for r in
                consulta("SELECT unidade, COUNT(*) AS n FROM aparelhos GROUP BY unidade")}
        # Contagem no inventário original (outros testes alteram estados no banco)
        from collections import Counter
        from database import INVENTARIO_INICIAL
        por = dict(Counter(a["estado"] for a in json.loads(INVENTARIO_INICIAL.read_text("utf-8"))))
        # Totais conferidos com os quadros de resumo da planilha
        self.assertEqual(total, 374)
        self.assertEqual(por, {"Bom": 81, "Regular": 188, "Ruim": 98, "Pendente de avaliação": 7})
        self.assertEqual(unid, {"Hospital Rio Grande": 113, "Maternidade": 148,
                                "Hospital Rio Grande e Maternidade": 113})
        # Todo estado do banco existe na lista oficial
        self.assertTrue(all(estados.valido(e) for e in por))
        self.login()
        html = self.c.get("/admin").get_data(as_text=True)
        for nome in ("LEITO 701", "HOTELARIA", "Admissão e Alta"):
            self.assertIn(nome, html)

    def test_cadastro_edicao_exclusao(self):
        t = self.login()
        r = self.criar(t, "SALA TESTE", "tst-01", unidade="Maternidade", tipo="HI-WALL")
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
        a = self.token_de("MAT-001")
        r = self.c.get(f"/a/{a['token']}")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        for t in ("HOTELARIA", "MAT-001", "Maternidade", "4783", "HI-WALL", "9.000 BTU/h", "ELGIN",
                  "Estado de conservação", "Regular", "Apresenta corrozão moderada", "Última atualização"):
            self.assertIn(t, html)
        self.assertNotIn("R$", html)  # valor de locação não aparece na página pública
        self.assertNotIn("LEITO 701", html)  # só o aparelho do QR
        self.assertEqual(self.c.get("/a/token-inexistente").status_code, 404)

    def test_pesquisa(self):
        self.login()
        lista = self.c.get("/admin?q=4783").get_data(as_text=True).split('class="lista"')[1].split("Backup")[0]
        self.assertIn("MAT-001", lista)  # pesquisa por patrimônio
        self.assertNotIn("HRG-001", lista)
        lista = self.c.get("/admin?unidade=Maternidade&estado=Ruim").get_data(as_text=True)
        lista = lista.split('class="lista"')[1].split("Backup")[0]
        self.assertEqual(lista.count('class="item"'), 6)

    def test_downloads(self):
        self.login()
        a = self.token_de("HRG-001")
        r = self.c.get(f"/admin/{a['id']}/etiqueta.png?baixar=1")
        self.assertEqual(r.mimetype, "image/png")
        self.assertIn("attachment", r.headers["Content-Disposition"])
        r = self.c.get("/admin/etiquetas.pdf?unidade=Maternidade")
        self.assertEqual(r.mimetype, "application/pdf")
        self.assertTrue(r.data.startswith(b"%PDF"))
        self.assertIn(b"/Count 25", r.data)  # 148 etiquetas / 6 por página = 25 páginas
        r = self.c.get("/admin/etiquetas.zip?estado=Pendente+de+avalia%C3%A7%C3%A3o")
        nomes = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
        self.assertEqual(len(nomes), 7)
        self.assertEqual(self.c.get(f"/admin/etiquetas/imprimir?ids={a['id']}").status_code, 200)

    def test_qr_aponta_para_aparelho_correto(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("opencv não instalado")
        self.login()
        det = cv2.QRCodeDetector()
        for codigo in ("HRG-001", "VULP-113"):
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
        # depois de restaurar, novos cadastros continuam funcionando (contador de ids ajustado)
        r = self.criar(t, "APÓS BACKUP", "POS-BKP-1")
        self.assertEqual(r.status_code, 302)
        novo = self.token_de("POS-BKP-1")
        self.assertIsNotNone(novo)
        self.c.post(f"/admin/{novo['id']}/excluir", data={"csrf_token": t})


class TestEstados(Base):
    """Fluxo de atualização com os estados oficiais."""

    def test_lista_oficial(self):
        self.assertEqual([e["nome"] for e in estados.listar()],
                         ["Bom", "Regular", "Ruim", "Pendente de avaliação"])

    def test_atualizar_estado_persiste(self):
        t = self.login()
        a = self.token_de("HRG-002")  # Ruim na planilha
        r = self.c.post(f"/admin/{a['id']}/estado",
                        data={"estado": "Bom", "observacao": "Aparelho revisado", "csrf_token": t})
        self.assertEqual(r.status_code, 302)
        # persistido no banco (nova conexão)
        row = consulta("SELECT estado FROM aparelhos WHERE id=?", (a["id"],))[0]
        hist = consulta("SELECT COUNT(*) AS n FROM historico WHERE aparelho_id=?", (a["id"],))[0]["n"]
        self.assertEqual(row["estado"], "Bom")
        self.assertGreaterEqual(hist, 1)
        # aparece na página pública, com a cor do estado
        html = self.c.get(f"/a/{a['token']}").get_data(as_text=True)
        self.assertIn('style="--estado: #16a34a"', html)
        self.assertIn("Aparelho revisado", html)
        # filtro pelo estado
        lista = self.c.get("/admin?estado=Bom&q=HRG-002").get_data(as_text=True).split('class="lista"')[1]
        self.assertIn("HRG-002", lista)
        lista = self.c.get("/admin?estado=Ruim&q=HRG-002").get_data(as_text=True)
        self.assertIn("Nenhum aparelho encontrado", lista)

    def test_estado_invalido_recusado(self):
        t = self.login()
        a = self.token_de("HRG-003")
        r = self.c.post(f"/admin/{a['id']}/estado", data={"estado": "inventado", "csrf_token": t},
                        follow_redirects=True)
        self.assertIn("Selecione um estado válido", r.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
