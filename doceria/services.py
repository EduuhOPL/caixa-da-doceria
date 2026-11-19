"""Regras de negócio: custo de receita, compras, vendas, consumo e caixa.

Todo o SQL daqui funciona igual no SQLite e no PostgreSQL (Supabase).
"""
from collections import OrderedDict

from .utils import num, plural


class BusinessError(ValueError):
    """Erro de regra de negócio que deve ser mostrado para a usuária."""


# --------------------------------------------------------------------------- #
# Ingredientes e compras
# --------------------------------------------------------------------------- #
def get_ingredient(db, user_id, ingredient_id):
    return db.execute(
        "SELECT * FROM ingredients WHERE id = ? AND user_id = ?", (ingredient_id, user_id)
    ).fetchone()


def list_ingredients(db, user_id, search=None):
    sql = """SELECT i.*, (SELECT COUNT(*) FROM recipe_items ri WHERE ri.ingredient_id = i.id) AS used_in
             FROM ingredients i WHERE i.user_id = ?"""
    params = [user_id]
    if search:
        sql += " AND lower(i.name) LIKE lower(?)"
        params.append(f"%{search}%")
    return db.execute(sql + " ORDER BY lower(i.name)", params).fetchall()


def stock_value(db, user_id):
    return db.execute(
        """SELECT COALESCE(SUM(CASE WHEN stock > 0 THEN stock ELSE 0 END * avg_cost), 0)
           FROM ingredients WHERE user_id = ?""",
        (user_id,),
    ).fetchone()[0]


def register_purchase(db, user_id, ingredient_id, quantity, total_price, date, supplier=None, notes=None):
    """Registra a compra, soma no estoque e recalcula o custo médio."""
    ing = get_ingredient(db, user_id, ingredient_id)
    if ing is None:
        raise BusinessError("Item não encontrado.")
    if quantity <= 0:
        raise BusinessError("A quantidade comprada precisa ser maior que zero.")

    current_stock = max(ing["stock"], 0)
    new_avg = (current_stock * ing["avg_cost"] + total_price) / (current_stock + quantity)
    db.execute(
        "UPDATE ingredients SET stock = stock + ?, avg_cost = ? WHERE id = ?",
        (quantity, new_avg, ingredient_id),
    )
    cur = db.execute(
        """INSERT INTO purchases (user_id, ingredient_id, ingredient_name, unit, date,
                                  quantity, total_price, supplier, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, ingredient_id, ing["name"], ing["unit"], date, quantity, total_price, supplier, notes),
    )
    return cur.lastrowid


def delete_purchase(db, user_id, purchase_id):
    """Apaga a compra e tira a quantidade do estoque."""
    p = db.execute(
        "SELECT * FROM purchases WHERE id = ? AND user_id = ?", (purchase_id, user_id)
    ).fetchone()
    if p is None:
        raise BusinessError("Compra não encontrada.")
    if p["ingredient_id"] is not None:
        db.execute(
            "UPDATE ingredients SET stock = stock - ? WHERE id = ?", (p["quantity"], p["ingredient_id"])
        )
    db.execute("DELETE FROM purchases WHERE id = ?", (purchase_id,))


# --------------------------------------------------------------------------- #
# Receitas
# --------------------------------------------------------------------------- #
def get_recipe(db, user_id, recipe_id):
    return db.execute(
        "SELECT * FROM recipes WHERE id = ? AND user_id = ?", (recipe_id, user_id)
    ).fetchone()


def list_recipes(db, user_id):
    return db.execute(
        "SELECT * FROM recipes WHERE user_id = ? ORDER BY lower(name)", (user_id,)
    ).fetchall()


def recipe_items(db, recipe_id):
    return db.execute(
        """SELECT ri.id, ri.quantity, i.id AS ingredient_id, i.name, i.unit, i.avg_cost, i.stock
           FROM recipe_items ri JOIN ingredients i ON i.id = ri.ingredient_id
           WHERE ri.recipe_id = ? ORDER BY lower(i.name)""",
        (recipe_id,),
    ).fetchall()


def recipe_cost(db, user_id, recipe_id, batches=1.0, margin=None):
    """Calcula o custo de `batches` receitas com o custo médio atual dos ingredientes."""
    recipe = get_recipe(db, user_id, recipe_id)
    if recipe is None:
        raise BusinessError("Receita não encontrada.")
    items, material, missing_price = [], 0.0, []
    for row in recipe_items(db, recipe_id):
        q = row["quantity"] * batches
        cost = q * row["avg_cost"]
        material += cost
        if row["avg_cost"] <= 0:
            missing_price.append(row["name"])
        items.append({"ingredient_id": row["ingredient_id"], "name": row["name"], "unit": row["unit"],
                      "quantity": q, "unit_cost": row["avg_cost"], "cost": cost, "stock": row["stock"]})
    for it in items:
        it["share"] = (it["cost"] / material * 100) if material else 0.0

    margin = recipe["target_margin"] if margin is None else margin
    other = recipe["other_costs"] * batches
    total = material + other
    total_yield = recipe["yield_qty"] * batches
    suggested = total * (1 + margin / 100)
    return {
        "recipe": recipe, "batches": batches, "items": items, "margin": margin,
        "material_cost": material, "other_costs": other, "total_cost": total,
        "yield_total": total_yield,
        "cost_per_unit": total / total_yield if total_yield else 0,
        "suggested_price": suggested,
        "suggested_per_unit": suggested / total_yield if total_yield else 0,
        "missing_price": missing_price,
        "short": [it["name"] for it in items if it["quantity"] > max(it["stock"], 0)],
    }


def save_recipe_items(db, user_id, recipe_id, items):
    """Substitui os ingredientes da receita. items = [(ingredient_id, qty_base), ...]"""
    merged = OrderedDict()
    for ingredient_id, quantity in items:
        if get_ingredient(db, user_id, ingredient_id) is None:
            raise BusinessError("Ingrediente inválido na receita.")
        merged[ingredient_id] = merged.get(ingredient_id, 0) + quantity
    db.execute("DELETE FROM recipe_items WHERE recipe_id = ?", (recipe_id,))
    for ingredient_id, quantity in merged.items():
        db.execute(
            "INSERT INTO recipe_items (recipe_id, ingredient_id, quantity) VALUES (?, ?, ?)",
            (recipe_id, ingredient_id, quantity),
        )


def batches_from_amount(recipe, amount, mode):
    """Quantidade vendida em unidades do rendimento (mode 'u') ou em receitas inteiras ('r')."""
    if mode == "r":
        return amount
    return amount / (recipe["yield_qty"] or 1)


# --------------------------------------------------------------------------- #
# Vendas
# --------------------------------------------------------------------------- #
SALES_SQL = """SELECT s.*, r.yield_qty, r.yield_unit FROM sales s
               LEFT JOIN recipes r ON r.id = s.recipe_id"""


def sale_qty_label(sale):
    """'100 unidades' ou '2 receitas' para mostrar na lista de vendas."""
    if sale.get("yield_qty"):
        return f"{num(sale['batches'] * sale['yield_qty'])} {sale['yield_unit']}"
    return f"{num(sale['batches'])} {plural(sale['batches'], 'receita', 'receitas')}"


def get_sale(db, user_id, sale_id):
    return db.execute(SALES_SQL + " WHERE s.id = ? AND s.user_id = ?", (sale_id, user_id)).fetchone()


def list_sales(db, user_id, start=None, end=None, limit=None, recipe_id=None, only_loss=False):
    sql, params = SALES_SQL + " WHERE s.user_id = ?", [user_id]
    if start:
        sql += " AND s.date BETWEEN ? AND ?"
        params += [start, end]
    if recipe_id:
        sql += " AND s.recipe_id = ?"
        params.append(recipe_id)
    if only_loss:
        sql += " AND s.price_charged < s.material_cost + s.other_costs"
    sql += " ORDER BY s.date DESC, s.id DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return db.execute(sql, params).fetchall()


def register_sale(db, user_id, recipe_id, batches, price_charged, date,
                  customer=None, other_costs=None, deduct_stock=True, notes=None):
    if batches <= 0:
        raise BusinessError("A quantidade vendida precisa ser maior que zero.")
    calc = recipe_cost(db, user_id, recipe_id, batches)
    recipe = calc["recipe"]
    if other_costs is None:
        other_costs = calc["other_costs"]

    cur = db.execute(
        """INSERT INTO sales (user_id, recipe_id, recipe_name, date, batches, customer,
                              price_charged, material_cost, other_costs, stock_deducted, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, recipe_id, recipe["name"], date, batches, customer, price_charged,
         calc["material_cost"], other_costs, 1 if deduct_stock else 0, notes),
    )
    sale_id = cur.lastrowid
    for it in calc["items"]:
        db.execute(
            """INSERT INTO sale_items (sale_id, ingredient_id, ingredient_name, unit, quantity, cost)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (sale_id, it["ingredient_id"], it["name"], it["unit"], it["quantity"], it["cost"]),
        )
        if deduct_stock:
            db.execute(
                "UPDATE ingredients SET stock = stock - ? WHERE id = ?", (it["quantity"], it["ingredient_id"])
            )
    return sale_id


def delete_sale(db, user_id, sale_id):
    """Apaga a venda e devolve o material ao estoque (se tinha sido baixado)."""
    sale = db.execute("SELECT * FROM sales WHERE id = ? AND user_id = ?", (sale_id, user_id)).fetchone()
    if sale is None:
        raise BusinessError("Venda não encontrada.")
    if sale["stock_deducted"]:
        for it in db.execute("SELECT * FROM sale_items WHERE sale_id = ?", (sale_id,)).fetchall():
            if it["ingredient_id"] is not None:
                db.execute(
                    "UPDATE ingredients SET stock = stock + ? WHERE id = ?", (it["quantity"], it["ingredient_id"])
                )
    db.execute("DELETE FROM sales WHERE id = ?", (sale_id,))


def sale_profit(sale):
    return sale["price_charged"] - sale["material_cost"] - sale["other_costs"]


# --------------------------------------------------------------------------- #
# Planejamento: material necessário para várias receitas
# --------------------------------------------------------------------------- #
def plan_production(db, user_id, plan):
    """plan = [(recipe_id, batches), ...] -> necessidade x estoque, lista de compras."""
    needs, recipes, total_cost = OrderedDict(), [], 0.0
    for recipe_id, batches in plan:
        calc = recipe_cost(db, user_id, recipe_id, batches)
        recipes.append(calc)
        total_cost += calc["total_cost"]
        for it in calc["items"]:
            n = needs.setdefault(it["ingredient_id"], {"name": it["name"], "unit": it["unit"], "needed": 0.0,
                                                       "stock": it["stock"], "unit_cost": it["unit_cost"]})
            n["needed"] += it["quantity"]
    rows, shopping_total = [], 0.0
    for ingredient_id, n in needs.items():
        n["missing"] = max(n["needed"] - max(n["stock"], 0), 0)
        n["missing_cost"] = n["missing"] * n["unit_cost"]
        n["ingredient_id"] = ingredient_id
        shopping_total += n["missing_cost"]
        rows.append(n)
    rows.sort(key=lambda r: (r["missing"] <= 0, r["name"].lower()))
    return {"recipes": recipes, "materials": rows, "total_cost": total_cost,
            "shopping_total": shopping_total, "missing_count": sum(1 for r in rows if r["missing"] > 0)}


# --------------------------------------------------------------------------- #
# Relatórios por período
# --------------------------------------------------------------------------- #
def period_summary(db, user_id, start, end):
    s = db.execute(
        """SELECT COUNT(*) AS n,
                  COALESCE(SUM(price_charged), 0) AS revenue,
                  COALESCE(SUM(material_cost), 0) AS material,
                  COALESCE(SUM(other_costs), 0) AS other,
                  COALESCE(SUM(CASE WHEN price_charged < material_cost + other_costs THEN 1 ELSE 0 END), 0) AS losses
           FROM sales WHERE user_id = ? AND date BETWEEN ? AND ?""",
        (user_id, start, end),
    ).fetchone()
    purchases = db.execute(
        "SELECT COALESCE(SUM(total_price), 0) FROM purchases WHERE user_id = ? AND date BETWEEN ? AND ?",
        (user_id, start, end),
    ).fetchone()[0]
    manual = {row["kind"]: row["total"] for row in db.execute(
        """SELECT kind, COALESCE(SUM(amount), 0) AS total FROM cash_entries
           WHERE user_id = ? AND date BETWEEN ? AND ? GROUP BY kind""",
        (user_id, start, end),
    ).fetchall()}
    revenue = s["revenue"]
    profit = revenue - s["material"] - s["other"]
    cash_in = revenue + manual.get("entrada", 0)
    cash_out = purchases + manual.get("saida", 0)
    return {
        "sales_count": s["n"], "revenue": revenue, "material_cost": s["material"], "other_costs": s["other"],
        "profit": profit, "margin": (profit / revenue * 100) if revenue else None, "loss_count": int(s["losses"]),
        "purchases": purchases, "manual_in": manual.get("entrada", 0), "manual_out": manual.get("saida", 0),
        "cash_in": cash_in, "cash_out": cash_out, "cash_balance": cash_in - cash_out,
        "net_result": profit + manual.get("entrada", 0) - manual.get("saida", 0),
    }


def material_consumption(db, user_id, start, end):
    """Quanto de cada material foi usado nas vendas do período, ao lado do que foi comprado."""
    rows = db.execute(
        """SELECT si.ingredient_id, si.ingredient_name AS name, si.unit,
                  SUM(si.quantity) AS quantity, SUM(si.cost) AS cost,
                  COUNT(DISTINCT s.recipe_name) AS recipes
           FROM sale_items si JOIN sales s ON s.id = si.sale_id
           WHERE s.user_id = ? AND s.date BETWEEN ? AND ?
           GROUP BY si.ingredient_id, si.ingredient_name, si.unit
           ORDER BY SUM(si.cost) DESC""",
        (user_id, start, end),
    ).fetchall()
    bought = {
        (r["ingredient_id"], r["unit"]): r
        for r in db.execute(
            """SELECT ingredient_id, unit, SUM(quantity) AS quantity, SUM(total_price) AS spent
               FROM purchases WHERE user_id = ? AND date BETWEEN ? AND ?
               GROUP BY ingredient_id, unit""",
            (user_id, start, end),
        ).fetchall()
    }
    result = []
    for r in rows:
        b = bought.get((r["ingredient_id"], r["unit"]))
        result.append({"name": r["name"], "unit": r["unit"], "quantity": r["quantity"], "cost": r["cost"],
                       "recipes": r["recipes"], "bought_qty": b["quantity"] if b else 0,
                       "bought_spent": b["spent"] if b else 0})
    return result


def consumption_by_recipe(db, user_id, start, end):
    return db.execute(
        """SELECT recipe_name, COUNT(*) AS sales, SUM(batches) AS batches,
                  SUM(price_charged) AS revenue, SUM(material_cost) AS material,
                  SUM(other_costs) AS other,
                  SUM(price_charged - material_cost - other_costs) AS profit
           FROM sales WHERE user_id = ? AND date BETWEEN ? AND ?
           GROUP BY recipe_name ORDER BY SUM(price_charged - material_cost - other_costs) DESC""",
        (user_id, start, end),
    ).fetchall()


def list_purchases(db, user_id, start, end):
    return db.execute(
        """SELECT * FROM purchases WHERE user_id = ? AND date BETWEEN ? AND ?
           ORDER BY date DESC, id DESC""",
        (user_id, start, end),
    ).fetchall()


def purchases_by_ingredient(db, user_id, start, end):
    return db.execute(
        """SELECT ingredient_name AS name, unit, COUNT(*) AS n,
                  SUM(quantity) AS quantity, SUM(total_price) AS spent
           FROM purchases WHERE user_id = ? AND date BETWEEN ? AND ?
           GROUP BY ingredient_name, unit ORDER BY SUM(total_price) DESC""",
        (user_id, start, end),
    ).fetchall()


def cash_movements(db, user_id, start, end):
    """Extrato do caixa: vendas (entrada), compras (saída) e lançamentos avulsos."""
    return db.execute(
        """SELECT 'venda' AS origin, id, date, 'entrada' AS kind, 'Venda' AS category,
                  recipe_name || CASE WHEN customer IS NOT NULL AND customer <> ''
                                      THEN ' · ' || customer ELSE '' END AS description,
                  price_charged AS amount, created_at
           FROM sales WHERE user_id = ? AND date BETWEEN ? AND ?
           UNION ALL
           SELECT 'compra', id, date, 'saida', 'Compra de material',
                  ingredient_name || CASE WHEN supplier IS NOT NULL AND supplier <> ''
                                          THEN ' · ' || supplier ELSE '' END,
                  total_price, created_at
           FROM purchases WHERE user_id = ? AND date BETWEEN ? AND ?
           UNION ALL
           SELECT 'avulso', id, date, kind, COALESCE(NULLIF(category, ''), 'Outros'),
                  description, amount, created_at
           FROM cash_entries WHERE user_id = ? AND date BETWEEN ? AND ?
           ORDER BY 3 DESC, 8 DESC""",
        (user_id, start, end) * 3,
    ).fetchall()


def low_stock(db, user_id):
    return db.execute(
        """SELECT * FROM ingredients WHERE user_id = ?
           AND (stock <= 0 OR (min_stock > 0 AND stock <= min_stock)) ORDER BY lower(name)""",
        (user_id,),
    ).fetchall()


def counts(db, user_id):
    return db.execute(
        """SELECT (SELECT COUNT(*) FROM ingredients WHERE user_id = ?) AS ingredients,
                  (SELECT COUNT(*) FROM recipes WHERE user_id = ?) AS recipes,
                  (SELECT COUNT(*) FROM sales WHERE user_id = ?) AS sales""",
        (user_id, user_id, user_id),
    ).fetchone()
