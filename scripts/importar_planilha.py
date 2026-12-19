"""
Converte a planilha oficial de inventário em database/inventario_inicial.json,
usado para popular o banco quando ele está vazio.

Uso:
    python scripts/importar_planilha.py caminho/da/planilha.xlsx

- Importa apenas aparelhos de ar-condicionado. Na aba VULP entram só
  Condensadora, Evaporadora e Split (TVs, frigobares e micro-ondas ficam de fora).
- Os textos são copiados exatamente como estão na planilha (apenas espaços nas
  pontas são removidos).
- O token de cada aparelho (usado no QR Code) é mantido se o código já existir no
  JSON anterior. Assim, rodar o script de novo NÃO invalida etiquetas já impressas.
"""
import json
import secrets
import sys
from pathlib import Path

import openpyxl

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "database" / "inventario_inicial.json"

# aba -> configuração de leitura (índices das colunas, começando em 0)
ABAS = {
    "Polyclima HRG": {
        "prefixo": "HRG", "unidade": "Hospital Rio Grande", "fornecedor": "Polyclima",
        "col": {"item": 0, "pavimento": 1, "ambiente": 2, "capacidade": 3, "tipo": 4,
                "marca": 5, "valor": 6, "estado": 7, "obs": 8},
    },
    "Polyclima maternidade": {
        "prefixo": "MAT", "unidade": "Maternidade", "fornecedor": "Polyclima",
        "col": {"item": 0, "ambiente": 1, "patrimonio": 2, "capacidade": 3, "tipo": 4,
                "marca": 5, "valor": 6, "estado": 7, "obs": 8},
    },
    "VULP HRG E MATERNIDADE": {
        "prefixo": "VULP", "unidade": "Hospital Rio Grande e Maternidade", "fornecedor": "VULP",
        "col": {"item": 0, "ambiente": 1, "tipo": 2, "patrimonio": 3, "valor": 4,
                "estado": 5, "obs": 6},
        "somente_tipos": ("Condensadora", "Evaporadora", "Split"),
    },
}


def texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.0f}".replace(",", ".") if v.is_integer() else str(v)
    return str(v).strip()


def ler(caminho: Path) -> list[dict]:
    wb = openpyxl.load_workbook(caminho, data_only=True, read_only=True)
    aparelhos = []
    for aba, cfg in ABAS.items():
        col = cfg["col"]
        for linha in wb[aba].iter_rows(values_only=True):
            item = linha[col["item"]] if linha else None
            if not isinstance(item, (int, float)):
                continue  # cabeçalho, títulos e quadros de resumo
            tipo = texto(linha[col["tipo"]])
            if "somente_tipos" in cfg and not tipo.startswith(cfg["somente_tipos"]):
                continue
            g = lambda k: texto(linha[col[k]]) if k in col else ""  # noqa: E731
            aparelhos.append({
                "codigo": f"{cfg['prefixo']}-{int(item):03d}",
                "nome": g("ambiente"),
                "unidade": cfg["unidade"],
                "fornecedor": cfg["fornecedor"],
                "pavimento": g("pavimento"),
                "capacidade": g("capacidade"),
                "tipo": tipo,
                "marca": g("marca"),
                "patrimonio": g("patrimonio"),
                "valor_locacao": g("valor"),
                "estado": g("estado"),
                "observacao": g("obs"),
            })
    return aparelhos


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    aparelhos = ler(Path(sys.argv[1]))

    codigos = [a["codigo"] for a in aparelhos]
    repetidos = {c for c in codigos if codigos.count(c) > 1}
    if repetidos:
        sys.exit(f"Códigos repetidos: {sorted(repetidos)}")

    anteriores = {}
    if DESTINO.exists():
        anteriores = {a["codigo"]: a["token"] for a in json.loads(DESTINO.read_text("utf-8"))}
    for a in aparelhos:
        a["token"] = anteriores.get(a["codigo"]) or secrets.token_urlsafe(8)

    DESTINO.write_text(json.dumps(aparelhos, ensure_ascii=False, indent=1), "utf-8")
    por_estado = {}
    for a in aparelhos:
        por_estado[a["estado"]] = por_estado.get(a["estado"], 0) + 1
    print(f"{len(aparelhos)} aparelhos gravados em {DESTINO.relative_to(RAIZ)}")
    print("Por estado:", por_estado)


if __name__ == "__main__":
    main()
