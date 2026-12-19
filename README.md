# HRG Clima 360 — Controle de ar-condicionados por QR Code

Sistema web (Python + Flask + PostgreSQL ou SQLite) para identificar e consultar o estado de cada
ar-condicionado por meio de um QR Code individual colado no aparelho.

- Cada aparelho tem nome, código único, localização, estado atual, observação e data da última atualização.
- Cada aparelho recebe um QR Code exclusivo. Ao escanear com a câmera do celular, abre a página daquele aparelho (sem instalar aplicativo).
- Painel administrativo protegido por senha: cadastrar, editar, excluir, pesquisar, filtrar por estado, atualizar estado, histórico de estados.
- Etiquetas para impressão: PNG individual, ZIP com todos os PNG, PDF A4 (6 etiquetas por página com linha de corte) e impressão direta pelo navegador. O **nome do aparelho aparece em destaque acima do QR Code** e o código abaixo.
- Backup/restauração dos dados em JSON pelo painel.

## Inventário e estados oficiais

Fonte: planilha **“Inventário de Ar-condicionado Polyclima e Vulp – Hospital Rio Grande e Maternidade”**.

- **Estados** (coluna “Estado de conservação”), exatamente como no documento:
  **Bom**, **Regular**, **Ruim** e **Pendente de avaliação**. Ficam definidos só em `estados.py`.
- **374 aparelhos** carregados automaticamente quando o banco está vazio (`database/inventario_inicial.json`):

| Aba da planilha | Códigos | Unidade no sistema | Qtd. |
|---|---|---|---|
| Polyclima HRG | `HRG-001` … `HRG-113` | Hospital Rio Grande | 113 |
| Polyclima maternidade | `MAT-001` … `MAT-148` | Maternidade | 148 |
| VULP HRG E MATERNIDADE (só Condensadora, Evaporadora e Split) | `VULP-001` … `VULP-113` | Hospital Rio Grande e Maternidade | 113 |

  O número do código é o “Item” da planilha. Nome = “Ambiente instalado”. Tombamento/Etiqueta vão para
  “Patrimônio”. Textos copiados sem alteração. O **valor de locação** aparece só no painel, nunca na página pública.
  TVs, frigobares e micro-ondas da aba VULP não são importados.

- Cada aparelho do inventário tem um **token fixo** no JSON. Se o banco for apagado (plano Free) e
  recarregado, os QR Codes já impressos continuam abrindo o aparelho certo (o estado volta ao da planilha,
  a menos que você restaure um backup).

Para gerar o JSON de novo a partir de uma planilha atualizada (mantém os tokens dos códigos existentes):

```bash
pip install openpyxl
```

```bash
python scripts/importar_planilha.py caminho/da/planilha.xlsx
```

## Estrutura

```
app.py                  Rotas Flask (páginas públicas, painel, downloads, backup)
config.py               Configurações via variáveis de ambiente
estados.py              Lista oficial de estados (único lugar onde são definidos)
scripts/importar_planilha.py  Converte a planilha de inventário no JSON inicial
database/__init__.py    Banco (PostgreSQL ou SQLite): tabelas, migração e carga do inventário
database/inventario_inicial.json  Inventário oficial (374 aparelhos)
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

Para rodar os mesmos testes no PostgreSQL, defina `TEST_DATABASE_URL` (as tabelas desse banco são apagadas).
O teste que lê o QR Code de volta usa `opencv-python-headless` (opcional; sem ele, esse teste é pulado).

## Publicar no Render (plano Free)

1. Envie este repositório para o GitHub.
2. No Render: **New → Blueprint**, selecione o repositório. O `render.yaml` já define tudo:
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn app:app --workers 1 --threads 4 --timeout 180 --bind 0.0.0.0:$PORT`
   - Health check: `/health`
3. O Render pedirá `ADMIN_PASSWORD` (senha do painel) e `DATABASE_URL` (endereço do banco no Neon — veja
   “Banco de dados” abaixo). `SECRET_KEY` é gerada automaticamente.
4. Após o deploy, acesse `https://SEU-SERVICO.onrender.com/login`.

Sem Blueprint (Web Service manual): Runtime **Python 3**, os mesmos comandos de build e start acima e as variáveis abaixo.

### Variáveis de ambiente

| Variável | Obrigatória | Descrição |
|---|---|---|
| `ADMIN_PASSWORD` | sim | Senha do painel administrativo |
| `SECRET_KEY` | sim | Chave das sessões (longa e aleatória) |
| `BASE_URL` | não | Endereço público usado nos QR Codes. Sem ela, usa `RENDER_EXTERNAL_URL` (definida pelo Render). Use se tiver domínio próprio. |
| `DATABASE_URL` | **sim no Render** | Endereço do PostgreSQL (Neon). Sem ela, usa SQLite local |
| `DATA_DIR` | não | Pasta do banco SQLite (só sem `DATABASE_URL`) |
| `NOME_ESTABELECIMENTO` | não | Nome exibido no sistema e nas etiquetas |
| `TIMEZONE` | não | Fuso das datas (padrão `America/Sao_Paulo`) |
| `SEED_INVENTARIO` | não | `1` (padrão) carrega o inventário oficial quando o banco está vazio; `0` desativa |

**Importante:** os QR Codes contêm o endereço público. Se o endereço mudar (outro nome de serviço
ou domínio), reimprima as etiquetas. Editar nome/código do aparelho **não** invalida o QR impresso —
ele usa um identificador interno fixo.

## Banco de dados

| Onde roda | Banco | Precisa configurar? |
|---|---|---|
| No computador (teste local) | SQLite (arquivo `database/aparelhos.db`) | Não |
| No Render Free | **PostgreSQL gratuito no Neon** | Sim: variável `DATABASE_URL` |

**Por que PostgreSQL no Render Free:** no plano gratuito o Render apaga os arquivos do servidor quando
ele reinicia, hiberna (após ~15 min sem acesso) ou recebe uma versão nova. Um banco SQLite seria perdido.
Com `DATABASE_URL` os dados ficam no Neon, fora do Render, e não se perdem.

### Criar o banco gratuito no Neon

1. Acesse neon.tech e entre com a conta do GitHub (ou Google).
2. Crie um projeto (nome: `hrg-clima-360`, região: São Paulo / `aws-sa-east-1`, se disponível).
3. Em **Connect**, copie a *connection string* (começa com `postgresql://` e termina com `sslmode=require`).
4. No Render, em **Environment**, cole em `DATABASE_URL` e salve. O serviço reinicia sozinho.

Na primeira inicialização o sistema cria as tabelas e carrega os 374 aparelhos do inventário.
Nas seguintes, usa os dados já salvos.

O plano gratuito do Neon “dorme” após alguns minutos sem uso; o primeiro acesso depois disso pode
levar alguns segundos a mais. O sistema reconecta sozinho.

### Backup

O painel continua com **Backup dos dados** (baixar/restaurar `.json`). O mesmo arquivo serve para
SQLite e PostgreSQL, então também é a forma de levar dados de um banco para o outro.

## Alterar a lista de estados

Edite apenas `estados.py` (nome, cor e descrição de cada estado). Painel, filtros, cartões de resumo,
página pública e validação passam a usar a lista automaticamente.
