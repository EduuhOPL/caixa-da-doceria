from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from . import services
from .db import IntegrityError, get_db
from .utils import INPUT_UNITS, USE_UNITS, current_month, inum, login_required, parse_number, to_base

bp = Blueprint("receitas", __name__, url_prefix="/receitas")
MARGINS = [50, 100, 150, 200]


def _ingredients(db):
    return services.list_ingredients(db, g.user["id"])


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
        raise ValueError("Informe o nome da receita.")
    items = []
    for ingredient_id, quantity, unit in zip(form.getlist("ingredient_id"), form.getlist("item_qty"), form.getlist("item_unit")):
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
        return [{"ingredient_id": i, "qty": q, "unit": u}
                for i, q, u in zip(form.getlist("ingredient_id"), form.getlist("item_qty"), form.getlist("item_unit"))]
    if recipe_id:
        return [{"ingredient_id": str(r["ingredient_id"]), "qty": inum(r["quantity"]), "unit": r["unit"]}
                for r in services.recipe_items(get_db(), recipe_id)]
    return [{}, {}, {}]


def _render_form(db, recipe, form, recipe_id=None):
    return render_template("receitas/form.html", recipe=recipe, form=form, ingredients=_ingredients(db),
                           rows=_form_rows(form, recipe_id), units_for=USE_UNITS, margins=MARGINS)


@bp.route("/")
@login_required
def index():
    db, uid, m = get_db(), g.user["id"], current_month()
    sold = {r["recipe_id"]: r["n"] for r in db.execute(
        """SELECT recipe_id, COUNT(*) AS n FROM sales WHERE user_id = ? AND date BETWEEN ? AND ?
           GROUP BY recipe_id""", (uid, m.start, m.end)).fetchall()}
    rows = [{"r": r, "calc": services.recipe_cost(db, uid, r["id"]), "sold": sold.get(r["id"], 0)}
            for r in services.list_recipes(db, uid)]
    return render_template("receitas/list.html", rows=rows, has_ingredients=bool(_ingredients(db)))


@bp.route("/nova", methods=("GET", "POST"))
@login_required
def create():
    db = get_db()
    form = request.form
    if not _ingredients(db):
        flash("Cadastre os itens do estoque antes de montar uma receita.", "info")
        return redirect(url_for("ingredientes.create"))
    if request.method == "POST":
        try:
            data, items = _read_recipe_form(db, form)
            cur = db.execute(
                """INSERT INTO recipes (user_id, name, category, yield_qty, yield_unit, other_costs, target_margin, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (g.user["id"], data["name"], data["category"], data["yield_qty"], data["yield_unit"],
                 data["other_costs"], data["target_margin"], data["notes"]),
            )
            services.save_recipe_items(db, g.user["id"], cur.lastrowid, items)
            db.commit()
            flash("Receita salva.", "success")
            return redirect(url_for("receitas.detail", id=cur.lastrowid))
        except IntegrityError:
            db.rollback()
            flash("Já existe uma receita com esse nome.", "error")
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")
    return _render_form(db, None, form)


@bp.route("/<int:id>")
@login_required
def detail(id):
    db = get_db()
    try:
        batches = parse_number(request.args.get("receitas"), 1) or 1
    except ValueError:
        batches = 1
    try:
        calc = services.recipe_cost(db, g.user["id"], id, batches)
    except services.BusinessError:
        abort(404)
    return render_template("receitas/detail.html", c=calc)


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
        except IntegrityError:
            db.rollback()
            flash("Já existe uma receita com esse nome.", "error")
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")
    return _render_form(db, recipe, form, id)


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    if services.get_recipe(db, g.user["id"], id) is None:
        abort(404)
    db.execute("DELETE FROM recipes WHERE id = ?", (id,))
    db.commit()
    flash("Receita excluída. As vendas já registradas foram mantidas.", "success")
    return redirect(url_for("receitas.index"))


@bp.route("/calcular")
@login_required
def price():
    """Calcula o preço de uma encomenda: receita, quantidade e margem."""
    db, uid = get_db(), g.user["id"]
    recipes = services.list_recipes(db, uid)
    if not recipes:
        flash("Cadastre uma receita primeiro.", "info")
        return redirect(url_for("receitas.index"))
    args, result, error = request.args, None, None
    recipe = services.get_recipe(db, uid, args.get("receita", type=int) or 0)
    if recipe:
        try:
            amount = parse_number(args.get("qtd"), None) or recipe["yield_qty"]
            mode = args.get("modo", "u")
            margin = parse_number(args.get("margem"), None)
            margin = recipe["target_margin"] if margin is None else margin
            calc = services.recipe_cost(db, uid, recipe["id"], services.batches_from_amount(recipe, amount, mode), margin)
            result = {"calc": calc, "amount": amount, "mode": mode, "margin": margin}
        except ValueError as e:
            error = str(e)
    return render_template("receitas/price.html", recipes=recipes, recipe=recipe, result=result,
                           error=error, margins=MARGINS)


@bp.route("/<int:id>/custo.json")
@login_required
def cost_json(id):
    """Usado pelo formulário de venda para mostrar custo e lucro enquanto a pessoa digita."""
    db = get_db()
    try:
        batches = parse_number(request.args.get("receitas"), 1) or 1
        calc = services.recipe_cost(db, g.user["id"], id, batches)
    except (ValueError, services.BusinessError) as e:
        return jsonify({"error": str(e)}), 400
    r = calc["recipe"]
    return jsonify({
        "name": r["name"], "batches": batches, "yield_qty": r["yield_qty"], "yield_unit": r["yield_unit"],
        "yield_total": calc["yield_total"], "margin": calc["margin"],
        "material_cost": round(calc["material_cost"], 2), "other_costs": round(calc["other_costs"], 2),
        "total_cost": round(calc["total_cost"], 2), "suggested_price": round(calc["suggested_price"], 2),
        "missing_stock": calc["short"],
    })
