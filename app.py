"""
Sistema de controle de ar-condicionados por QR Code.

Executar localmente:  python app.py
Produção (Render):     gunicorn app:app
"""
import hmac
import io
import json
import secrets
import time
from datetime import datetime
from functools import wraps
from zoneinfo import ZoneInfo

from flask import (
    Flask, Response, abort, flash, g, redirect, render_template, request,
    send_file, session, url_for,
)

import estados
from config import Config
from database import COLUNAS_EXTRAS, ErroIntegridade, agora_iso, get_db, init_db, novo_token
from services import etiquetas, qrcodes

app = Flask(__name__)
app.config.from_object(Config)
init_db(app)

LIMITE_CAMPO = {
    "nome": 80, "codigo": 40, "localizacao": 80, "observacao": 500,
    "unidade": 80, "fornecedor": 60, "pavimento": 30, "capacidade": 30, "tipo": 60,
    "marca": 40, "patrimonio": 40, "valor_locacao": 30,
}
CAMPOS_EDITAVEIS = ("nome", "codigo", "localizacao", "estado", "observacao", *COLUNAS_EXTRAS)
CAMPOS_BUSCA = ("nome", "codigo", "localizacao", "unidade", "pavimento", "tipo", "marca", "patrimonio")


# --------------------------------------------------------------------------- utilidades

def url_publica(aparelho) -> str:
    """Endereço que vai dentro do QR Code (sempre o endereço público do sistema)."""
    base = app.config["BASE_URL"] or request.url_root.rstrip("/")
    return base + url_for("aparelho_publico", token=aparelho["token"])


def buscar(aparelho_id: int):
    a = get_db().execute("SELECT * FROM aparelhos WHERE id = ?", (aparelho_id,)).fetchone()
    if a is None:
        abort(404)
    return a


def local_texto(a) -> str:
    """Localização completa: unidade · pavimento · localização livre."""
    partes = [a["unidade"], f"Pavimento {a['pavimento']}" if a["pavimento"] else "", a["localizacao"]]
    return " · ".join(p for p in partes if p)


def para_etiqueta(a) -> dict:
    d = dict(a)
    d["localizacao"] = local_texto(a)
    return d


def filtros_da_query():
    return {
        "q": request.args.get("q", "").strip(),
        "estado": request.args.get("estado", ""),
        "unidade": request.args.get("unidade", ""),
    }


def consultar(filtros, ids=None):
    """Aparelhos conforme pesquisa/filtros. Se ids for informado, retorna só esses."""
    sql, params = "SELECT * FROM aparelhos WHERE 1=1", []
    if ids:
        sql += f" AND id IN ({','.join('?' * len(ids))})"
        params += ids
    else:
        if filtros["q"]:
            sql += " AND (" + " OR ".join(f"{c} LIKE ?" for c in CAMPOS_BUSCA) + ")"
            params += [f"%{filtros['q']}%"] * len(CAMPOS_BUSCA)
        if filtros["estado"] == "__sem__":
            codigos = [e["codigo"] for e in estados.listar()]
            if codigos:
                sql += f" AND estado NOT IN ({','.join('?' * len(codigos))})"
                params += codigos
        elif filtros["estado"]:
            sql += " AND estado = ?"
            params.append(filtros["estado"])
        if filtros["unidade"]:
            sql += " AND unidade = ?"
            params.append(filtros["unidade"])
    sql += " ORDER BY codigo"
    return get_db().execute(sql, params).fetchall()


def ids_da_query():
    bruto = request.args.get("ids", "")
    return [int(x) for x in bruto.split(",") if x.strip().isdigit()]


def aparelhos_para_etiquetas():
    return [para_etiqueta(a) for a in consultar(filtros_da_query(), ids_da_query())]


def unidades():
    return [r["unidade"] for r in get_db().execute(
        "SELECT DISTINCT unidade FROM aparelhos WHERE unidade <> '' ORDER BY unidade")]


@app.template_filter("data_hora")
def data_hora(valor: str) -> str:
    if not valor:
        return "—"
    try:
        dt = datetime.fromisoformat(valor).astimezone(ZoneInfo(app.config["TIMEZONE"]))
    except (ValueError, KeyError):
        return valor
    return dt.strftime("%d/%m/%Y às %H:%M")


@app.context_processor
def contexto_global():
    return {
        "estabelecimento": app.config["NOME_ESTABELECIMENTO"],
        "estados_lista": estados.listar(),
        "estado_de": estados.obter,
        "rotulo_estado": estados.ROTULO,
        "local_texto": local_texto,
        "logado": session.get("admin", False),
        "csrf_token": session.get("csrf_token", ""),
        "ano": datetime.now().year,
    }


# --------------------------------------------------------------------------- segurança

@app.before_request
def proteger_formularios():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    if request.method == "POST":
        enviado = request.form.get("csrf_token", "")
        if not hmac.compare_digest(enviado, session["csrf_token"]):
            abort(400, "Formulário expirado. Recarregue a página e tente novamente.")


def login_obrigatorio(f):
    @wraps(f)
    def interno(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("login", proximo=request.full_path))
        return f(*args, **kwargs)
    return interno


_tentativas: dict[str, list[float]] = {}


def bloqueado(ip: str) -> bool:
    agora = time.time()
    _tentativas[ip] = [t for t in _tentativas.get(ip, []) if agora - t < 600]
    return len(_tentativas[ip]) >= 5


# --------------------------------------------------------------------------- páginas públicas

@app.route("/")
def inicio():
    if session.get("admin"):
        return redirect(url_for("painel"))
    return render_template("publico/inicio.html")


@app.route("/a/<token>")
def aparelho_publico(token):
    a = get_db().execute("SELECT * FROM aparelhos WHERE token = ?", (token,)).fetchone()
    if a is None:
        return render_template("publico/nao_encontrado.html"), 404
    resp = Response(render_template("publico/aparelho.html", a=a, estado=estados.obter(a["estado"])))
    resp.headers["Cache-Control"] = "no-store"  # sempre mostra o estado mais recente
    return resp


@app.route("/health")
def health():
    get_db().execute("SELECT 1")
    return {"status": "ok"}


# --------------------------------------------------------------------------- login

@app.route("/login", methods=["GET", "POST"])
def login():
    proximo = request.values.get("proximo") or url_for("painel")
    if not proximo.startswith("/") or proximo.startswith("//"):
        proximo = url_for("painel")
    if request.method == "POST":
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
        if bloqueado(ip):
            flash("Muitas tentativas. Aguarde alguns minutos.", "erro")
        elif hmac.compare_digest(request.form.get("senha", ""), app.config["ADMIN_PASSWORD"]):
            session.clear()
            session.permanent = True
            session["admin"] = True
            session["csrf_token"] = secrets.token_urlsafe(32)
            return redirect(proximo)
        else:
            _tentativas.setdefault(ip, []).append(time.time())
            flash("Senha incorreta.", "erro")
    return render_template("login.html", proximo=proximo)


@app.post("/logout")
def logout():
    session.clear()
    flash("Você saiu do painel.", "ok")
    return redirect(url_for("login"))


# --------------------------------------------------------------------------- painel

@app.route("/admin")
@login_obrigatorio
def painel():
    filtros = filtros_da_query()
    lista = consultar(filtros)

    # Contagem por estado para os cartões de resumo
    contagem = {}
    for row in get_db().execute("SELECT estado, COUNT(*) AS n FROM aparelhos GROUP BY estado"):
        chave = row["estado"] if estados.valido(row["estado"]) else "__sem__"
        contagem[chave] = contagem.get(chave, 0) + row["n"]
    total = sum(contagem.values())

    aviso_url = not app.config["BASE_URL"] and request.host.split(":")[0] in ("localhost", "127.0.0.1")
    return render_template(
        "admin/painel.html", lista=lista, f=filtros, q=filtros["q"], filtro=filtros["estado"],
        unidades=unidades(), contagem=contagem, total=total, aviso_url=aviso_url,
    )


def ler_formulario():
    dados = {k: request.form.get(k, "").strip()[:n] for k, n in LIMITE_CAMPO.items()}
    dados["codigo"] = dados["codigo"].upper()
    dados["estado"] = request.form.get("estado", "")
    erros = []
    if not dados["nome"]:
        erros.append("Informe o nome do ar-condicionado.")
    if not dados["codigo"]:
        erros.append("Informe o código de identificação.")
    if dados["estado"] and not estados.valido(dados["estado"]):
        erros.append("Estado inválido.")
    return dados, erros


@app.route("/admin/novo", methods=["GET", "POST"])
@login_obrigatorio
def novo():
    dados = {c: "" for c in CAMPOS_EDITAVEIS}
    if request.method == "POST":
        dados, erros = ler_formulario()
        if not erros:
            db = get_db()
            ts = agora_iso()
            try:
                campos = ("token", *CAMPOS_EDITAVEIS, "criado_em", "atualizado_em")
                valores = (novo_token(), *(dados[c] for c in CAMPOS_EDITAVEIS), ts, ts)
                novo_id = db.execute(
                    f"INSERT INTO aparelhos ({','.join(campos)}) VALUES ({','.join('?' * len(campos))})"
                    " RETURNING id",
                    valores,
                ).fetchone()["id"]
                if dados["estado"]:
                    db.execute(
                        "INSERT INTO historico (aparelho_id, estado, observacao, registrado_em)"
                        " VALUES (?, ?, ?, ?)", (novo_id, dados["estado"], "Cadastro", ts),
                    )
                db.commit()
                flash(f"{dados['nome']} cadastrado. O QR Code já está disponível.", "ok")
                return redirect(url_for("editar", aparelho_id=novo_id))
            except ErroIntegridade:
                db.rollback()
                erros.append(f"Já existe um aparelho com o código {dados['codigo']}.")
        for e in erros:
            flash(e, "erro")
    return render_template("admin/form.html", a=None, dados=dados, unidades=unidades())


@app.route("/admin/<int:aparelho_id>", methods=["GET", "POST"])
@login_obrigatorio
def editar(aparelho_id):
    a = buscar(aparelho_id)
    dados = dict(a)
    if request.method == "POST":
        dados, erros = ler_formulario()
        if not erros:
            db = get_db()
            mudou_estado = dados["estado"] != a["estado"]
            ts = agora_iso()
            try:
                db.execute(
                    f"UPDATE aparelhos SET {', '.join(c + '=?' for c in CAMPOS_EDITAVEIS)},"
                    " atualizado_em=? WHERE id=?",
                    (*(dados[c] for c in CAMPOS_EDITAVEIS), ts, aparelho_id),
                )
                if mudou_estado and dados["estado"]:
                    db.execute(
                        "INSERT INTO historico (aparelho_id, estado, observacao, registrado_em)"
                        " VALUES (?, ?, ?, ?)", (aparelho_id, dados["estado"], dados["observacao"], ts),
                    )
                db.commit()
                flash("Alterações salvas.", "ok")
                return redirect(url_for("editar", aparelho_id=aparelho_id))
            except ErroIntegridade:
                db.rollback()
                erros.append(f"Já existe um aparelho com o código {dados['codigo']}.")
        for e in erros:
            flash(e, "erro")
        dados["token"] = a["token"]
        dados["id"] = a["id"]
    historico = get_db().execute(
        "SELECT * FROM historico WHERE aparelho_id = ? ORDER BY registrado_em DESC, id DESC LIMIT 20",
        (aparelho_id,),
    ).fetchall()
    return render_template("admin/form.html", a=a, dados=dados, historico=historico,
                           url=url_publica(a), unidades=unidades())


@app.post("/admin/<int:aparelho_id>/estado")
@login_obrigatorio
def atualizar_estado(aparelho_id):
    a = buscar(aparelho_id)
    novo_estado = request.form.get("estado", "")
    obs = request.form.get("observacao", "").strip()[: LIMITE_CAMPO["observacao"]]
    if not estados.valido(novo_estado):
        flash("Selecione um estado válido.", "erro")
    else:
        ts = agora_iso()
        db = get_db()
        db.execute(
            "UPDATE aparelhos SET estado=?, observacao=?, atualizado_em=? WHERE id=?",
            (novo_estado, obs or a["observacao"], ts, aparelho_id),
        )
        db.execute(
            "INSERT INTO historico (aparelho_id, estado, observacao, registrado_em) VALUES (?, ?, ?, ?)",
            (aparelho_id, novo_estado, obs, ts),
        )
        db.commit()
        flash(f"Estado de {a['nome']} atualizado para \"{estados.obter(novo_estado)['nome']}\".", "ok")
    destino = request.form.get("voltar", "")
    if destino.startswith("/") and not destino.startswith("//"):
        return redirect(destino)
    return redirect(url_for("painel"))


@app.post("/admin/<int:aparelho_id>/excluir")
@login_obrigatorio
def excluir(aparelho_id):
    a = buscar(aparelho_id)
    db = get_db()
    db.execute("DELETE FROM aparelhos WHERE id = ?", (aparelho_id,))
    db.commit()
    flash(f"{a['nome']} ({a['codigo']}) foi excluído.", "ok")
    return redirect(url_for("painel"))


# --------------------------------------------------------------------------- QR Codes e etiquetas

def _download(dados: bytes, nome: str, mimetype: str, baixar: bool = True):
    return send_file(io.BytesIO(dados), mimetype=mimetype, as_attachment=baixar, download_name=nome)


@app.route("/admin/<int:aparelho_id>/qr.png")
@login_obrigatorio
def qr_png(aparelho_id):
    a = buscar(aparelho_id)
    return _download(qrcodes.qr_png_bytes(url_publica(a)),
                     f"QR_{qrcodes.nome_arquivo(a['codigo'])}.png", "image/png",
                     baixar=request.args.get("baixar") == "1")


@app.route("/admin/<int:aparelho_id>/etiqueta.png")
@login_obrigatorio
def etiqueta_png(aparelho_id):
    a = buscar(aparelho_id)
    png = qrcodes.etiqueta_png_bytes(a["nome"], a["codigo"], local_texto(a), url_publica(a),
                                     app.config["NOME_ESTABELECIMENTO"])
    return _download(png, f"{qrcodes.nome_arquivo(a['codigo'])}_{qrcodes.nome_arquivo(a['nome'])}.png",
                     "image/png", baixar=request.args.get("baixar") == "1")


@app.route("/admin/etiquetas")
@login_obrigatorio
def pagina_etiquetas():
    filtros = filtros_da_query()
    return render_template("admin/etiquetas.html", lista=consultar(filtros), f=filtros,
                           unidades=unidades())


@app.route("/admin/etiquetas/imprimir")
@login_obrigatorio
def imprimir_etiquetas():
    return render_template("admin/imprimir.html", lista=aparelhos_para_etiquetas())


@app.route("/admin/etiquetas.pdf")
@login_obrigatorio
def etiquetas_pdf():
    lista = aparelhos_para_etiquetas()
    pdf = etiquetas.gerar_pdf(lista, url_publica, app.config["NOME_ESTABELECIMENTO"])
    nome = "etiquetas.pdf" if len(lista) != 1 else f"etiqueta_{qrcodes.nome_arquivo(lista[0]['codigo'])}.pdf"
    return _download(pdf, nome, "application/pdf", baixar=request.args.get("baixar", "1") == "1")


@app.route("/admin/etiquetas.zip")
@login_obrigatorio
def etiquetas_zip():
    lista = aparelhos_para_etiquetas()
    dados = qrcodes.zip_etiquetas(lista, url_publica, app.config["NOME_ESTABELECIMENTO"])
    return _download(dados, "qrcodes_ar_condicionados.zip", "application/zip")


# --------------------------------------------------------------------------- backup

@app.route("/admin/backup.json")
@login_obrigatorio
def exportar_backup():
    db = get_db()
    dados = {
        "versao": 1,
        "gerado_em": agora_iso(),
        "aparelhos": [dict(r) for r in db.execute("SELECT * FROM aparelhos ORDER BY id")],
        "historico": [dict(r) for r in db.execute("SELECT * FROM historico ORDER BY id")],
    }
    nome = f"backup_ar_condicionados_{datetime.now():%Y-%m-%d_%H%M}.json"
    return _download(json.dumps(dados, ensure_ascii=False, indent=2).encode(), nome, "application/json")


@app.post("/admin/backup")
@login_obrigatorio
def importar_backup():
    arquivo = request.files.get("arquivo")
    try:
        dados = json.load(arquivo)
        aparelhos = dados["aparelhos"]
        historico = dados.get("historico", [])
        campos_a = ("id", "token", "nome", "codigo", "localizacao", "estado", "observacao",
                    *COLUNAS_EXTRAS, "criado_em", "atualizado_em")
        campos_h = ("id", "aparelho_id", "estado", "observacao", "registrado_em")
        db = get_db()
        with db.transacao():
            db.execute("DELETE FROM historico")
            db.execute("DELETE FROM aparelhos")
            db.executemany(
                f"INSERT INTO aparelhos ({','.join(campos_a)}) VALUES ({','.join('?' * len(campos_a))})",
                [tuple(a.get(c, "") for c in campos_a) for a in aparelhos],
            )
            db.executemany(
                f"INSERT INTO historico ({','.join(campos_h)}) VALUES ({','.join('?' * len(campos_h))})",
                [tuple(h.get(c, "") for c in campos_h) for h in historico],
            )
            db.ajustar_sequencias()
        flash(f"Backup restaurado: {len(aparelhos)} aparelho(s). Os QR Codes impressos continuam válidos.", "ok")
    except Exception as exc:  # noqa: BLE001 — qualquer arquivo inválido
        flash(f"Não foi possível restaurar o backup: {exc}", "erro")
    return redirect(url_for("painel"))


# --------------------------------------------------------------------------- erros

@app.errorhandler(404)
def nao_encontrado(_e):
    return render_template("publico/nao_encontrado.html"), 404


@app.errorhandler(400)
def requisicao_invalida(e):
    return render_template("erro.html", mensagem=e.description), 400


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
