"""
LISTA OFICIAL DE ESTADOS DOS AR-CONDICIONADOS
=============================================

>>> PENDENTE: aguardando o PDF oficial com a lista de estados. <<<

Este é o ÚNICO lugar do sistema onde os estados são definidos. Quando o PDF
for recebido, os estados serão cadastrados aqui exatamente como aparecem no
documento (nome, descrição e demais informações), sem inventar ou alterar nada.

Formato de cada estado:
    {
        "codigo": "identificador-interno-sem-espacos",  # gravado no banco
        "nome": "Nome exatamente como no PDF",           # exibido na tela
        "descricao": "Texto do PDF, se houver",
        "cor": "#RRGGBB",                                # cor do destaque visual
    }

Enquanto a lista estiver vazia, o sistema funciona normalmente (cadastro,
QR Codes, etiquetas, página pública), e todos os aparelhos aparecem como
"Estado não definido".
"""

ESTADOS: list[dict] = []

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
