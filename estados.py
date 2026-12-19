"""
LISTA OFICIAL DE ESTADOS DOS AR-CONDICIONADOS
=============================================

Fonte: planilha "Inventário de Ar-condicionado Polyclima e Vulp - Hospital Rio Grande
e Maternidade", coluna "Estado de conservação" (abas Polyclima HRG, Polyclima
maternidade e VULP HRG E MATERNIDADE).

Os nomes estão exatamente como no documento. O documento não traz descrição para
os estados, então o campo "descricao" fica vazio. As cores servem apenas para
o destaque visual na tela.

Este é o ÚNICO lugar do sistema onde os estados são definidos.
"""

ESTADOS: list[dict] = [
    {"codigo": "Bom", "nome": "Bom", "descricao": "", "cor": "#16a34a"},
    {"codigo": "Regular", "nome": "Regular", "descricao": "", "cor": "#d97706"},
    {"codigo": "Ruim", "nome": "Ruim", "descricao": "", "cor": "#dc2626"},
    {"codigo": "Pendente de avaliação", "nome": "Pendente de avaliação", "descricao": "", "cor": "#4f46e5"},
]

# Rótulo usado na interface (nome da coluna no documento).
ROTULO = "Estado de conservação"

# Exibição usada quando o aparelho ainda não tem estado (ou o estado não existe mais na lista).
SEM_ESTADO = {
    "codigo": "",
    "nome": "Estado não definido",
    "descricao": "",
    "cor": "#64748b",
}


def listar() -> list[dict]:
    return ESTADOS


def obter(codigo: str | None) -> dict:
    """Retorna o estado pelo código; se não existir, retorna SEM_ESTADO."""
    for estado in ESTADOS:
        if estado["codigo"] == codigo:
            return estado
    return SEM_ESTADO


def valido(codigo: str | None) -> bool:
    return any(e["codigo"] == codigo for e in ESTADOS)
