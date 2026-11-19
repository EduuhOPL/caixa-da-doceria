"""Comando `flask --app doceria seed-demo`: cria uma conta de demonstração com dados."""
import secrets
from datetime import date, timedelta

import click
from flask.cli import with_appcontext
from werkzeug.security import generate_password_hash

from . import services
from .db import get_db

DEMO_EMAIL = "demo@doceria.local"

INGREDIENTS = [
    # nome, unidade, preço pago, quantidade da embalagem (unid. base), estoque mínimo
    ("Farinha de trigo", "g", 6.50, 1000, 1000),
    ("Açúcar", "g", 5.20, 1000, 1000),
    ("Ovos", "un", 18.00, 30, 12),
    ("Leite", "ml", 5.50, 1000, 1000),
    ("Óleo", "ml", 8.90, 900, 300),
    ("Cenoura", "g", 6.00, 1000, 500),
    ("Chocolate em pó 50%", "g", 14.90, 200, 200),
    ("Leite condensado", "g", 7.50, 395, 790),
    ("Creme de leite", "g", 4.20, 200, 400),
    ("Manteiga", "g", 12.90, 200, 200),
    ("Fermento em pó", "g", 4.50, 100, 50),
    ("Chocolate granulado", "g", 9.80, 500, 200),
    ("Forminha nº 5", "un", 6.00, 100, 50),
    ("Caixa para bolo", "un", 3.50, 1, 3),
]

# quantas embalagens de cada item foram compradas na demonstração (padrão 3)
PACKS = {"Leite condensado": 14, "Chocolate em pó 50%": 6, "Creme de leite": 4,
         "Chocolate granulado": 3, "Ovos": 1, "Caixa para bolo": 6}

RECIPES = [
    ("Bolo de cenoura com cobertura", "Bolos", 1, "bolo (20 fatias)", 4.0, 120, [
        ("Farinha de trigo", 240), ("Açúcar", 300), ("Ovos", 3), ("Óleo", 240), ("Cenoura", 300),
        ("Fermento em pó", 15), ("Chocolate em pó 50%", 60), ("Manteiga", 20), ("Leite", 60),
        ("Caixa para bolo", 1),
    ]),
    ("Brigadeiro tradicional", "Docinhos", 25, "unidades", 1.5, 150, [
        ("Leite condensado", 395), ("Manteiga", 15), ("Chocolate em pó 50%", 40),
        ("Chocolate granulado", 120), ("Forminha nº 5", 25),
    ]),
    ("Bolo de chocolate", "Bolos", 1, "bolo (16 fatias)", 4.0, 120, [
        ("Farinha de trigo", 360), ("Açúcar", 300), ("Ovos", 4), ("Leite", 240), ("Óleo", 120),
        ("Chocolate em pó 50%", 120), ("Fermento em pó", 15), ("Leite condensado", 395),
        ("Creme de leite", 200), ("Caixa para bolo", 1),
    ]),
]


@click.command("seed-demo")
@click.option("--password", default=None, help="Senha da conta de exemplo (padrão: gerada aleatoriamente).")
@with_appcontext
def seed_demo_command(password):
    """Cria a conta demo@doceria.local com dados de exemplo e uma senha aleatória (mostrada uma vez)."""
    db = get_db()
    password = password or secrets.token_urlsafe(9)
    if db.execute("SELECT 1 FROM users WHERE email = ?", (DEMO_EMAIL,)).fetchone():
        click.echo("A conta de demonstração já existe.")
        return
    uid = db.execute(
        "INSERT INTO users (name, email, business_name, password_hash) VALUES (?, ?, ?, ?)",
        ("Maria Doceira", DEMO_EMAIL, "Doces da Maria", generate_password_hash(password)),
    ).lastrowid
    today = date.today()
    ids = {}
    for name, unit, price, pack, min_stock in INGREDIENTS:
        ids[name] = db.execute(
            "INSERT INTO ingredients (user_id, name, unit, min_stock) VALUES (?, ?, ?, ?)",
            (uid, name, unit, min_stock),
        ).lastrowid
        packs = PACKS.get(name, 3)
        services.register_purchase(
            db, uid, ids[name], pack * packs, price * packs, (today - timedelta(days=11)).isoformat(),
            "Atacadão",
        )
    recipe_ids = {}
    for name, cat, yq, yu, other, margin, items in RECIPES:
        rid = db.execute(
            """INSERT INTO recipes (user_id, name, category, yield_qty, yield_unit, other_costs, target_margin)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uid, name, cat, yq, yu, other, margin),
        ).lastrowid
        services.save_recipe_items(db, uid, rid, [(ids[i], q) for i, q in items])
        recipe_ids[name] = rid
    sales = [
        ("Bolo de cenoura com cobertura", 1, 55.00, "Ana", 9),
        ("Brigadeiro tradicional", 4, 150.00, "Festa da Júlia", 7),
        ("Bolo de chocolate", 1, 35.00, "Carlos", 5),
        ("Brigadeiro tradicional", 2, 70.00, "Paula", 3),
        ("Bolo de chocolate", 1, 75.00, "Escritório", 1),
    ]
    for recipe, batches, price, customer, days_ago in sales:
        services.register_sale(
            db, uid, recipe_ids[recipe], batches, price, (today - timedelta(days=days_ago)).isoformat(),
            customer=customer,
        )
    db.execute(
        "INSERT INTO cash_entries (user_id, date, kind, category, description, amount) VALUES (?, ?, ?, ?, ?, ?)",
        (uid, (today - timedelta(days=4)).isoformat(), "saida", "Gás", "Botijão de gás", 120.00),
    )
    db.commit()
    click.echo(f"Conta de demonstração criada: {DEMO_EMAIL} / senha {password}")
