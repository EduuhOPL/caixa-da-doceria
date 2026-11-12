import sqlite3

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import INPUT_UNITS, inum, UNITS_FOR_BASE, login_required, parse_number, to_base

bp = Blueprint("receitas", __name__, url_prefix="/receitas")


def _ingredients(db):
    return db.execute(
        "SELECT * FROM ingredients WHERE user_id = ? ORDER BY name COLLATE NOCASE", (g.user["id"],)
    ).fetchall()


def _read_recipe_form(db, form):
    data = {
        "name": form.get("name", "").strip(),
        "category": form.get("category", "").strip() or None,
        "yield_qty": parse_number(form.get("yield_qty"), 1) or 1,
        "yield_unit": form.get("yield_unit", "").strip() or "unidades",
        "other_costs": parse_number(form.get("other_costs"), 0),
        "target_margin": parse_number(form.get("target_margin"), 100),
        "notes": form.get("notes", "").strip() or None,
    }
    if not data["name"]:
        raise ValueError("Dê um nome para a receita.")

    ids = form.getlist("ingredient_id")
    quantities = form.getlist("item_qty")
    units = form.getlist("item_unit")
    items = []
    for ingredient_id, quantity, unit in zip(ids, quantities, units):
        if not ingredient_id or not quantity.strip():
            continue
        ing = services.get_ingredient(db, g.user["id"], int(ingredient_id))
        if ing is None:
            raise ValueError("Ingrediente inválido.")
        q = parse_number(quantity)
        if q <= 0:
            continue
        if unit not in INPUT_UNITS or INPUT_UNITS[unit][0] != ing["unit"]:
            unit = ing["unit"]
        items.append((ing["id"], to_base(q, unit, ing["unit"])))
    if not items:
        raise ValueError("Adicione pelo menos um ingrediente com quantidade.")
    return data, items


def _form_rows(form, recipe_id=None):
    """Linhas de ingrediente para preencher o formulário (após erro ou na edição)."""
    if form.get("name") is not None:
        return [
            {"ingredient_id": i, "qty": q, "unit": u}
            for i, q, u in zip(form.getlist("ingredient_id"), form.getlist("item_qty"), form.getlist("item_unit"))
        ]
    if recipe_id:
        return [
            {"ingredient_id": str(r["ingredient_id"]), "qty": inum(r["quantity"]), "unit": r["unit"]}
            for r in services.recipe_items(get_db(), recipe_id)
        ]
    return []


@bp.route("/")
@login_required
def index():
    db = get_db()
    recipes = db.execute(
        "SELECT * FROM recipes WHERE user_id = ? ORDER BY category, name COLLATE NOCASE", (g.user["id"],)
    ).fetchall()
    rows = []
    for r in recipes:
        calc = services.recipe_cost(db, g.user["id"], r["id"])
        stats = db.execute(
            """SELECT COUNT(*) AS n, AVG(price_charged) AS avg_price,
                      SUM(price_charged - material_cost - other_costs) AS profit
               FROM sales WHERE recipe_id = ?""",
            (r["id"],),
        ).fetchone()
        rows.append({"r": r, "calc": calc, "stats": stats})
    return render_template("receitas/list.html", rows=rows)


@bp.route("/nova", methods=("GET", "POST"))
@login_required
def create():
    db = get_db()
    form = request.form
    if request.method == "POST":
        try:
            data, items = _read_recipe_form(db, form)
            cur = db.execute(
                """INSERT INTO recipes (user_id, name, category, yield_qty, yield_unit,
                                        other_costs, target_margin, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (g.user["id"], data["name"], data["category"], data["yield_qty"], data["yield_unit"],
                 data["other_costs"], data["target_margin"], data["notes"]),
            )
            services.save_recipe_items(db, g.user["id"], cur.lastrowid, items)
            db.commit()
            flash(f"Receita “{data['name']}” salva.", "success")
            return redirect(url_for("receitas.detail", id=cur.lastrowid))
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Você já tem uma receita com esse nome.", "error")
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")
    return render_template(
        "receitas/form.html", recipe=None, form=form, ingredients=_ingredients(db),
        rows=_form_rows(form), units_for=UNITS_FOR_BASE,
    )


@bp.route("/<int:id>")
@login_required
def detail(id):
    db = get_db()
    batches = request.args.get("receitas", "1")
    try:
        batches = parse_number(batches, 1) or 1
    except ValueError:
        batches = 1
    try:
        calc = services.recipe_cost(db, g.user["id"], id, batches)
    except services.BusinessError:
        abort(404)
    sales = db.execute(
        "SELECT * FROM sales WHERE recipe_id = ? ORDER BY date DESC, id DESC LIMIT 10", (id,)
    ).fetchall()
    return render_template("receitas/detail.html", c=calc, sales=sales, profit_of=services.sale_profit)


@bp.route("/<int:id>/editar", methods=("GET", "POST"))
@login_required
def edit(id):
    db = get_db()
    recipe = services.get_recipe(db, g.user["id"], id)
    if recipe is None:
        abort(404)
    form = request.form
    if request.method == "POST":
        try:
            data, items = _read_recipe_form(db, form)
            db.execute(
                """UPDATE recipes SET name = ?, category = ?, yield_qty = ?, yield_unit = ?,
                       other_costs = ?, target_margin = ?, notes = ? WHERE id = ?""",
                (data["name"], data["category"], data["yield_qty"], data["yield_unit"],
                 data["other_costs"], data["target_margin"], data["notes"], id),
            )
            services.save_recipe_items(db, g.user["id"], id, items)
            db.commit()
            flash("Receita atualizada.", "success")
            return redirect(url_for("receitas.detail", id=id))
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Você já tem uma receita com esse nome.", "error")
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")
    return render_template(
        "receitas/form.html", recipe=recipe, form=form, ingredients=_ingredients(db),
        rows=_form_rows(form, id), units_for=UNITS_FOR_BASE,
    )


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    recipe = services.get_recipe(db, g.user["id"], id)
    if recipe is None:
        abort(404)
    db.execute("DELETE FROM recipes WHERE id = ?", (id,))
    db.commit()
    flash(f"Receita “{recipe['name']}” excluída. As vendas antigas continuam no histórico.", "success")
    return redirect(url_for("receitas.index"))


@bp.route("/<int:id>/custo.json")
@login_required
def cost_json(id):
    """Usado pelo formulário de venda para mostrar custo e lucro em tempo real."""
    db = get_db()
    try:
        batches = parse_number(request.args.get("receitas"), 1) or 1
        calc = services.recipe_cost(db, g.user["id"], id, batches)
    except (ValueError, services.BusinessError) as e:
        return jsonify({"error": str(e)}), 400
    r = calc["recipe"]
    return jsonify(
        {
            "name": r["name"],
            "batches": batches,
            "yield_total": calc["yield_total"],
            "yield_unit": r["yield_unit"],
            "material_cost": round(calc["material_cost"], 2),
            "other_costs": round(calc["other_costs"], 2),
            "total_cost": round(calc["total_cost"], 2),
            "suggested_price": round(calc["suggested_price"], 2),
            "missing_stock": [
                it["name"] for it in calc["items"] if it["quantity"] > max(it["stock"], 0)
            ],
        }
    )
