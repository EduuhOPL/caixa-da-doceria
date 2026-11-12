# 🧁 Doceria — Controle de Caixa

Sistema web para quem faz **bolos e doces** controlar receitas, materiais, compras, vendas e lucro.

## O que o sistema faz

| Área | Para que serve |
|---|---|
| **Cadastro / login** | Cada doceira tem sua conta; os dados de uma pessoa não aparecem para outra. |
| **Ingredientes** | Farinha, leite condensado, ovos, caixinhas, forminhas… com estoque, estoque mínimo e **custo médio**. Aceita g/kg, ml/L, unidade/dúzia. |
| **Compras** | Registra o que foi comprado e quanto custou: soma no estoque, recalcula o custo médio e lança a saída no caixa. |
| **Receitas** | Monte a receita com os ingredientes e o sistema calcula **custo total, custo por unidade e preço sugerido** (pela margem desejada). |
| **Vendas** | Escolha a receita, quantas receitas fez e **o valor que cobrou** → o sistema mostra na hora se deu **lucro ou prejuízo**, dá baixa no estoque e guarda quanto material foi usado. |
| **Caixa** | Extrato com tudo que entrou (vendas) e saiu (compras + despesas como gás, luz, aluguel). Saldo do período. |
| **Relatórios** | Para qualquer período: faturamento, custo, lucro, margem, **quantidade de cada material usada em todas as receitas**, comparada com o que foi comprado; resultado por receita; exportação CSV (abre no Excel). |
| **Planejar** | Escolha várias receitas (ex.: encomendas da semana) e veja quanto material precisa, o que falta no estoque e quanto vai gastar — a **lista de compras**. |

### Como o lucro é calculado

```
Lucro da venda = valor cobrado − custo dos ingredientes usados − outros custos (embalagem, gás, entrega…)
```

O custo dos ingredientes usa o **custo médio ponderado** das compras. O material consumido em cada venda é
gravado no momento da venda, então mudar uma receita depois não altera o histórico.

**Lucro × Caixa:** o lucro olha o material que foi *usado*; o caixa olha o dinheiro que *entrou e saiu*
(comprar 5 kg de farinha sai do caixa agora, mas só vira custo quando for usada numa receita).

## Versão web (sem instalar nada)

O arquivo `web/caixa-da-doceria.html` é o mesmo sistema como página única, publicada no claude.ai
com banco de dados online. Funciona no celular e no computador; os dados ficam salvos na própria página.

## Como rodar (versão Flask)

Precisa de Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python run.py                      # abre em http://localhost:5000
```

O banco de dados (SQLite) é criado sozinho em `instance/doceria.sqlite`. Para fazer backup basta copiar esse arquivo.

Para ver o sistema com dados de exemplo:

```bash
flask --app doceria seed-demo      # cria demo@doceria.local / senha doce123
```

### Configuração (variáveis de ambiente)

| Variável | Padrão | Uso |
|---|---|---|
| `SECRET_KEY` | chave de desenvolvimento | **Troque em produção** (protege o login). |
| `DATABASE_PATH` | `instance/doceria.sqlite` | Onde fica o banco de dados. |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Endereço do servidor. Use `HOST=0.0.0.0` para acessar pelo celular na mesma rede. |

## Testes

```bash
pip install -r requirements-dev.txt
pytest
```

## Estrutura

```
doceria/
  __init__.py      cria o app Flask
  schema.sql       tabelas do banco
  services.py      regras de negócio (custos, estoque, lucro, relatórios)
  auth.py          cadastro, login, perfil
  ingredientes.py  compras.py  receitas.py  vendas.py  caixa.py  relatorios.py
  templates/       telas (HTML)
  static/          estilo e JavaScript
tests/             testes automáticos
run.py             inicia o servidor
```
