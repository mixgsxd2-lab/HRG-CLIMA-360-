# HRG Clima 360 — Controle de ar-condicionados por QR Code

Sistema web (Python + Flask + SQLite) para identificar e consultar o estado de cada
ar-condicionado por meio de um QR Code individual colado no aparelho.

- Cada aparelho tem nome, código único, localização, estado atual, observação e data da última atualização.
- Cada aparelho recebe um QR Code exclusivo. Ao escanear com a câmera do celular, abre a página daquele aparelho (sem instalar aplicativo).
- Painel administrativo protegido por senha: cadastrar, editar, excluir, pesquisar, filtrar por estado, atualizar estado, histórico de estados.
- Etiquetas para impressão: PNG individual, ZIP com todos os PNG, PDF A4 (6 etiquetas por página com linha de corte) e impressão direta pelo navegador. O **nome do aparelho aparece em destaque acima do QR Code** e o código abaixo.
- Backup/restauração dos dados em JSON pelo painel.

> **Estados dos aparelhos:** a lista oficial de estados será definida a partir do PDF fornecido
> pelo cliente e cadastrada **somente** em `estados.py`. Enquanto a lista estiver vazia, todos os
> aparelhos aparecem como “Estado não definido”, e o restante do sistema funciona normalmente.

## Estrutura

```
app.py                  Rotas Flask (páginas públicas, painel, downloads, backup)
config.py               Configurações via variáveis de ambiente
estados.py              Lista oficial de estados (único lugar onde são definidos)
database/__init__.py    Banco SQLite: tabelas, conexão e aparelhos de exemplo
services/qrcodes.py     Geração de QR Codes e etiquetas PNG / ZIP
services/etiquetas.py   Geração do PDF de etiquetas (ReportLab)
templates/              Páginas HTML (Jinja2)
static/                 CSS, JavaScript, ícone e fontes (DejaVu, para acentos nas etiquetas)
tests/                  Testes automáticos
render.yaml             Configuração de publicação no Render (Blueprint)
requirements.txt        Dependências
```

## Executar localmente

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env             # edite ADMIN_PASSWORD e SECRET_KEY
```

```bash
python app.py
```

Acesse http://localhost:5000 e entre com a senha de `ADMIN_PASSWORD`
(se não definida, a senha local é `admin123` — **troque em produção**).

> Para testar o QR Code com o celular na mesma rede Wi-Fi, defina `BASE_URL=http://IP-DO-COMPUTADOR:5000`
> no `.env`; caso contrário o QR aponta para `localhost`, que não abre no celular.

### Testes

```bash
python -m unittest discover -s tests -v
```

O teste que lê o QR Code de volta usa `opencv-python-headless` (opcional; sem ele, esse teste é pulado).

## Publicar no Render (plano Free)

1. Envie este repositório para o GitHub.
2. No Render: **New → Blueprint**, selecione o repositório. O `render.yaml` já define tudo:
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn app:app --workers 1 --threads 4 --timeout 60 --bind 0.0.0.0:$PORT`
   - Health check: `/health`
3. O Render pedirá o valor de `ADMIN_PASSWORD` (senha do painel). `SECRET_KEY` é gerada automaticamente.
4. Após o deploy, acesse `https://SEU-SERVICO.onrender.com/login`.

Sem Blueprint (Web Service manual): Runtime **Python 3**, os mesmos comandos de build e start acima e as variáveis abaixo.

### Variáveis de ambiente

| Variável | Obrigatória | Descrição |
|---|---|---|
| `ADMIN_PASSWORD` | sim | Senha do painel administrativo |
| `SECRET_KEY` | sim | Chave das sessões (longa e aleatória) |
| `BASE_URL` | não | Endereço público usado nos QR Codes. Sem ela, usa `RENDER_EXTERNAL_URL` (definida pelo Render). Use se tiver domínio próprio. |
| `DATA_DIR` | não | Pasta do banco SQLite (ex.: `/var/data` com disco persistente) |
| `NOME_ESTABELECIMENTO` | não | Nome exibido no sistema e nas etiquetas |
| `TIMEZONE` | não | Fuso das datas (padrão `America/Sao_Paulo`) |
| `SEED_EXEMPLOS` | não | `1` cria 6 aparelhos de exemplo quando o banco está vazio; `0` desativa |

**Importante:** os QR Codes contêm o endereço público. Se o endereço mudar (outro nome de serviço
ou domínio), reimprima as etiquetas. Editar nome/código do aparelho **não** invalida o QR impresso —
ele usa um identificador interno fixo.

## Persistência do banco no Render — leia antes de usar em produção

O plano **Free** do Render tem estas limitações (conforme a documentação do Render):

- **Sistema de arquivos efêmero:** arquivos gravados no servidor (incluindo o SQLite) são perdidos
  quando o serviço é reiniciado, publicado novamente ou “acorda” depois de hibernar.
- **Sem disco persistente:** discos persistentes só existem em planos pagos.
- **Hibernação:** após ~15 minutos sem acessos o serviço hiberna; o próximo acesso demora
  cerca de 1 minuto para abrir.

O que este projeto oferece:

1. **Backup e restauração pelo painel** (Aparelhos → “Backup dos dados”): baixe o `.json` após
   alterações e restaure se os dados forem perdidos. Os QR Codes impressos continuam funcionando
   após a restauração, porque o identificador de cada aparelho é preservado.
2. **Disco persistente (recomendado para uso real):** mude o serviço para um plano pago
   (ex.: Starter), adicione um disco montado em `/var/data` e defina `DATA_DIR=/var/data`.
   O trecho já está comentado no `render.yaml`. Nada no código precisa mudar.
3. Evite depender de arquivos temporários: o banco fica sempre em `DATA_DIR`.

Resumindo: o plano Free serve para testar e demonstrar; para guardar os estados de forma
confiável no dia a dia, use o disco persistente (plano pago) ou faça backups frequentes.

## Como cadastrar os estados oficiais

Edite apenas `estados.py`, preenchendo `ESTADOS` exatamente como no documento oficial:

```python
ESTADOS = [
    {"codigo": "identificador", "nome": "Nome exato do PDF", "descricao": "Texto do PDF", "cor": "#RRGGBB"},
]
```

Painel, filtros, cartões de resumo, página pública e validação passam a usar a lista automaticamente.
