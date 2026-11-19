-- Esquema do banco de dados da Doceria (SQLite)
-- Todas as quantidades de ingredientes ficam na UNIDADE BASE: g, ml ou un.
-- Todos os custos de ingrediente (avg_cost) são por unidade base (ex.: R$ por grama).

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    business_name TEXT,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Ingredientes / materiais (farinha, leite condensado, caixinhas, forminhas...)
CREATE TABLE IF NOT EXISTS ingredients (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    unit       TEXT NOT NULL CHECK (unit IN ('g', 'ml', 'un')),
    stock      REAL NOT NULL DEFAULT 0,
    avg_cost   REAL NOT NULL DEFAULT 0,   -- custo médio por unidade base
    min_stock  REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, name)
);

-- Compras de material (saída de caixa + entrada no estoque)
CREATE TABLE IF NOT EXISTS purchases (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ingredient_id   INTEGER REFERENCES ingredients(id) ON DELETE SET NULL,
    ingredient_name TEXT NOT NULL,
    unit            TEXT NOT NULL,
    date            TEXT NOT NULL,
    quantity        REAL NOT NULL,         -- em unidade base
    total_price     REAL NOT NULL,
    supplier        TEXT,
    notes           TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Receitas (bolo de cenoura, brigadeiro, ...)
CREATE TABLE IF NOT EXISTS recipes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    category      TEXT,
    yield_qty     REAL NOT NULL DEFAULT 1,     -- rendimento (ex.: 30)
    yield_unit    TEXT NOT NULL DEFAULT 'un',  -- ex.: unidades, fatias, kg
    other_costs   REAL NOT NULL DEFAULT 0,     -- gás, energia, embalagem... por receita
    target_margin REAL NOT NULL DEFAULT 100,   -- margem desejada em %
    notes         TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS recipe_items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id     INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id) ON DELETE RESTRICT,
    quantity      REAL NOT NULL               -- em unidade base, para 1 receita
);

-- Vendas / encomendas (entrada de caixa + baixa de material)
CREATE TABLE IF NOT EXISTS sales (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipe_id      INTEGER REFERENCES recipes(id) ON DELETE SET NULL,
    recipe_name    TEXT NOT NULL,
    date           TEXT NOT NULL,
    batches        REAL NOT NULL DEFAULT 1,   -- quantas receitas foram feitas
    customer       TEXT,
    price_charged  REAL NOT NULL,             -- valor que a doceira cobrou
    material_cost  REAL NOT NULL,             -- custo dos ingredientes usados
    other_costs    REAL NOT NULL DEFAULT 0,   -- embalagem, gás, entrega...
    stock_deducted INTEGER NOT NULL DEFAULT 1,
    notes          TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Retrato do material consumido em cada venda (não muda se a receita mudar depois)
CREATE TABLE IF NOT EXISTS sale_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id         INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    ingredient_id   INTEGER REFERENCES ingredients(id) ON DELETE SET NULL,
    ingredient_name TEXT NOT NULL,
    unit            TEXT NOT NULL,
    quantity        REAL NOT NULL,
    cost            REAL NOT NULL
);

-- Lançamentos avulsos no caixa (aluguel, gás, luz, entrada extra...)
CREATE TABLE IF NOT EXISTS cash_entries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date        TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('entrada', 'saida')),
    category    TEXT,
    description TEXT NOT NULL,
    amount      REAL NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Tentativas de entrada que falharam (limita quem tenta adivinhar a senha)
CREATE TABLE IF NOT EXISTS login_attempts (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    ip    TEXT NOT NULL,
    at    REAL NOT NULL            -- horário em segundos (epoch)
);
CREATE INDEX IF NOT EXISTS idx_login_attempts_email ON login_attempts (email, at);
CREATE INDEX IF NOT EXISTS idx_login_attempts_ip ON login_attempts (ip, at);

CREATE INDEX IF NOT EXISTS idx_purchases_user_date ON purchases (user_id, date);
CREATE INDEX IF NOT EXISTS idx_sales_user_date ON sales (user_id, date);
CREATE INDEX IF NOT EXISTS idx_cash_user_date ON cash_entries (user_id, date);
CREATE INDEX IF NOT EXISTS idx_recipe_items_recipe ON recipe_items (recipe_id);
CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON sale_items (sale_id);
