# Caixa da Doceria

Sistema para quem faz **bolos e doces** controlar receitas, estoque, compras, vendas e lucro.
Feito em Python (Flask). Os dados ficam no **Supabase** (PostgreSQL) ou, para testar no computador, num arquivo SQLite.

## Telas

| Tela | Para que serve |
|---|---|
| **Resumo** | Vendas, custo, lucro e saldo do mês; últimas vendas; itens para repor. |
| **Vendas** | Nova venda informando a quantidade como a doceira pensa (ex.: 100 brigadeiros) e o valor cobrado. O lucro aparece enquanto ela digita. |
| **Receitas** | Custo de cada receita, custo por unidade e preço sugerido. **Calcular preço** de uma encomenda. |
| **Estoque** | Itens com quantidade, preço médio pago e situação (Normal, Baixo, Sem estoque); compras do mês; **lista de compras** para a produção planejada. |
| **Financeiro** | Entradas, saídas e saldo; resultado do período (vendas, custos, lucro bruto, despesas); material usado; lucro por receita; movimentações; planilhas para Excel. |

O visual é o mesmo da versão web (`web/caixa-da-doceria.html`): menu lateral no computador, menu fixo embaixo no celular,
tabelas que viram lista em telas pequenas. Ícones: [Phosphor Icons](https://phosphoricons.com) (licença MIT).

### Como o lucro é calculado

```
Lucro da venda = valor cobrado − ingredientes usados − custos extras (embalagem, gás, entrega)
```

O custo dos ingredientes usa o **custo médio ponderado** das compras, e o material de cada venda é gravado no momento
da venda (mudar a receita depois não altera o histórico).

## Ligar no Supabase

1. Crie um projeto em [supabase.com](https://supabase.com). Para o Brasil, escolha a região **South America (São Paulo)**.
   Guarde a **senha do banco** que você definir.
2. No painel do projeto, clique em **Connect** (no topo) e copie a connection string do **Session pooler**
   (porta 5432). Ela é parecida com:
   ```
   postgresql://postgres.abcdefghijkl:[YOUR-PASSWORD]@aws-0-sa-east-1.pooler.supabase.com:5432/postgres
   ```
   Troque `[YOUR-PASSWORD]` pela senha do banco. Se a senha tiver caracteres como `@`, `#` ou `/`, use a versão codificada
   (ex.: `@` vira `%40`).
3. Crie o arquivo `.env` (copie de `.env.example`) e coloque:
   ```
   SECRET_KEY=uma-frase-longa-e-aleatoria
   DATABASE_URL=postgresql://postgres.abcdefghijkl:SUA_SENHA@aws-0-sa-east-1.pooler.supabase.com:5432/postgres?sslmode=require
   ```
4. Instale e rode:
   ```bash
   pip install -r requirements.txt
   python run.py
   ```
   As tabelas são criadas sozinhas na primeira execução (ou com `flask --app doceria init-db`).
   Se preferir, cole o conteúdo de `doceria/schema_postgres.sql` no **SQL Editor** do Supabase.

**Transaction pooler (porta 6543)** também funciona: o sistema já desliga os *prepared statements*, que esse modo não aceita.

**Segurança:** todas as tabelas são criadas com **RLS ligado e sem políticas**. Assim, a API pública do Supabase
(chave `anon`) não lê nem grava nada; só o sistema, que conecta direto no Postgres com a senha do banco.
Nunca coloque o `.env` no GitHub (ele já está no `.gitignore`).

## Rodar no computador sem Supabase

Sem `DATABASE_URL`, o sistema usa SQLite em `instance/doceria.sqlite`.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
flask --app doceria seed-demo      # opcional: cria demo@doceria.local com uma senha aleatória (mostrada na tela)
python run.py                      # http://localhost:5000
```

`flask --app doceria seed-demo` também funciona com o Supabase (cria a conta de exemplo lá).

## Publicar na Vercel

O projeto já vem pronto para a Vercel: `app.py` é o ponto de entrada, `vercel.json` fixa a função em
**São Paulo (gru1)**, a mesma região do Supabase, e na Vercel o sistema abre uma conexão curta por acesso.

1. Em [vercel.com](https://vercel.com), entre com o GitHub e clique em **Add New → Project**.
2. Escolha o repositório `ml-afiliados` e clique em **Import**. Não precisa mudar Framework, Build ou Output.
3. Antes de clicar em **Deploy**, abra **Environment Variables** e adicione:
   - `DATABASE_URL`: a connection string do **Transaction pooler** do Supabase (porta **6543**), sem aspas:
     `postgresql://postgres.SEU_PROJETO:SUA_SENHA@aws-1-sa-east-1.pooler.supabase.com:6543/postgres?sslmode=require`
   - `SECRET_KEY`: uma frase longa e aleatória (gere com `python -c "import secrets; print(secrets.token_hex(32))"`).
4. Clique em **Deploy**. No primeiro acesso as tabelas são criadas no Supabase; depois é só criar a conta na tela de cadastro.

A Vercel publica a branch principal (`main`). Toda alteração enviada para ela é publicada sozinha.
Se faltar alguma variável, a página de erro da Vercel mostra qual configurar.

Outros serviços (Render, Railway, Fly.io, VPS) também funcionam, com `gunicorn "doceria:create_app()" --bind 0.0.0.0:$PORT`.

## Variáveis de ambiente

| Variável | Padrão | Uso |
|---|---|---|
| `DATABASE_URL` | vazio (usa SQLite) | Connection string do Supabase/PostgreSQL. |
| `ALLOW_REGISTRATION` | `0` | O cadastro só abre enquanto não existe nenhuma conta; `1` reabre para criar outra. |
| `SECRET_KEY` | chave de desenvolvimento | **Troque em produção** (protege o login). |
| `SESSION_COOKIE_SECURE` | `0` (`1` na Vercel) | `1` em produção com HTTPS. |
| `DB_POOL` | `1` (`0` na Vercel) | `0` desliga o pool e abre uma conexão por acesso (serverless). |
| `DB_POOL_SIZE` | `5` | Máximo de conexões abertas com o banco (com pool). |
| `DATABASE_PATH` | `instance/doceria.sqlite` | Arquivo SQLite (só sem `DATABASE_URL`). |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Endereço do `python run.py`. |

## Segurança

O que o sistema já faz sozinho:

- **Tentativas de senha limitadas:** 5 erros no mesmo e-mail (ou 20 no mesmo aparelho) bloqueiam a entrada por 15 minutos.
  O controle fica no banco, porque na Vercel cada acesso é uma função separada.
- **Senhas:** mínimo de 8 caracteres, sem as senhas óbvias (`12345678`, `senha123`…), guardadas só com hash. Trocar a senha pede a senha atual e
  desconecta os outros aparelhos. O tempo de resposta do login é o mesmo para e-mail que existe e que não existe.
- **Sessão:** cookie `__Host-session` (só HTTPS, sem domínio), `HttpOnly`, `SameSite=Lax`; vale por 14 dias.
- **Cabeçalhos do navegador:** política de conteúdo (CSP) que só aceita o próprio JavaScript do sistema, bloqueio de iframe, `nosniff`,
  HSTS, `Referrer-Policy` e `Permissions-Policy`.
- **Páginas privadas** não ficam guardadas no navegador (`no-store`) e o site não aparece em buscadores (`noindex`, `robots.txt`).
- **Formulários:** proteção contra envio forjado (CSRF), limite de 1 MB por envio, valores numéricos limitados e endereço de retorno do login
  restrito ao próprio site.
- **Cadastro fechado** depois da primeira conta (`ALLOW_REGISTRATION=1` reabre).
- **Banco:** consultas parametrizadas (sem injeção de SQL); no Supabase as tabelas têm RLS ligado e sem permissões para a API pública (`anon`/`authenticated`).

O que fica por sua conta:

- Use senhas longas e únicas e ative a **verificação em duas etapas** no GitHub, na Vercel e no Supabase.
- Troque a senha do banco no Supabase se ela já passou por chat, e-mail ou qualquer lugar fora do painel da Vercel.
- Nunca coloque no GitHub o `.env`, a `DATABASE_URL`, a `SECRET_KEY` nem a chave `service_role` do Supabase.
- O Supabase gratuito não faz cópia de segurança automática com histórico: de vez em quando baixe as planilhas (CSV) das telas Vendas e Financeiro.

## Testes

```bash
pip install -r requirements-dev.txt
pytest                                             # SQLite
TEST_DATABASE_URL=postgresql://... pytest          # também no PostgreSQL (o banco é APAGADO a cada teste)
```

Use em `TEST_DATABASE_URL` um banco só para testes, nunca o do Supabase com dados reais.

## Estrutura

```
doceria/
  __init__.py          cria o app Flask (lê o .env)
  db.py                conexão SQLite ou PostgreSQL (pool de conexões)
  schema.sql           tabelas para SQLite
  schema_postgres.sql  tabelas para PostgreSQL/Supabase (com RLS)
  services.py          regras de negócio (custos, estoque, lucro, relatórios)
  auth.py  main.py  vendas.py  receitas.py  ingredientes.py  compras.py  caixa.py  relatorios.py
  templates/           telas
  static/              estilo, JavaScript e ícones
web/caixa-da-doceria.html   versão web (página única publicada no claude.ai)
tests/                      testes automáticos
run.py                      inicia o servidor no computador
app.py, vercel.json         publicação na Vercel
```
