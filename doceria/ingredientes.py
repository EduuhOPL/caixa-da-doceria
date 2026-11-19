from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import services
from .db import IntegrityError, get_db
from .utils import BASE_UNITS, BIG_UNIT, BUY_UNITS, login_required, parse_number, to_base

bp = Blueprint("ingredientes", __name__, url_prefix="/estoque")


def _read_form(form, base_unit):
    """Lê o formulário do item e devolve valores já na unidade base."""
    data = {"name": form.get("name", "").strip()}
    if not data["name"]:
        raise ValueError("Informe o nome do item.")
    min_stock = parse_number(form.get("min_stock"), 0)
    data["min_stock"] = to_base(min_stock, form.get("min_unit") or base_unit, base_unit)
    stock = parse_number(form.get("stock"), None, allow_negative=True)
    data["stock"] = None if stock is None else to_base(stock, form.get("stock_unit") or base_unit, base_unit)
    price = parse_number(form.get("ref_price"), None)
    ref_qty = parse_number(form.get("ref_qty"), None) or 1
    data["avg_cost"] = None if price is None else price / to_base(ref_qty, form.get("ref_unit") or base_unit, base_unit)
    return data


def _render_form(ing, form, history=(), used=()):
    return render_template("ingredientes/form.html", ing=ing, form=form, base_units=BASE_UNITS,
                           units_for=BUY_UNITS, big_unit=BIG_UNIT, history=history, used=used,
                           next_url=request.args.get("next", ""))


@bp.route("/")
@login_required
def index():
    db, uid = get_db(), g.user["id"]
    q = request.args.get("q", "").strip()
    rows = services.list_ingredients(db, uid, q)
    total = sum(max(r["stock"], 0) * r["avg_cost"] for r in rows)
    return render_template("ingredientes/list.html", rows=rows, q=q, total=total,
                           has_any=bool(rows) or bool(q), has_recipes=bool(services.list_recipes(db, uid)))


@bp.route("/novo", methods=("GET", "POST"))
@login_required
def create():
    form = request.form
    if request.method == "POST":
        base_unit = form.get("unit")
        db = get_db()
        try:
            if base_unit not in BASE_UNITS:
                raise ValueError("Escolha a unidade de medida.")
            data = _read_form(form, base_unit)
            cur = db.execute(
                "INSERT INTO ingredients (user_id, name, unit, stock, avg_cost, min_stock) VALUES (?, ?, ?, ?, ?, ?)",
                (g.user["id"], data["name"], base_unit, data["stock"] or 0, data["avg_cost"] or 0, data["min_stock"]),
            )
            db.commit()
            flash(f"Item “{data['name']}” cadastrado.", "success")
            nxt = form.get("next")
            if nxt == "compra":
                return redirect(url_for("compras.create", ingrediente=cur.lastrowid))
            if form.get("again"):
                return redirect(url_for("ingredientes.create"))
            return redirect(url_for("ingredientes.index"))
        except IntegrityError:
            db.rollback()
            flash("Já existe um item com esse nome.", "error")
        except ValueError as e:
            db.rollback()
            flash(str(e), "error")
    return _render_form(None, form)


@bp.route("/<int:id>/editar", methods=("GET", "POST"))
@login_required
def edit(id):
    db = get_db()
    ing = services.get_ingredient(db, g.user["id"], id)
    if ing is None:
        abort(404)
    form = request.form
    if request.method == "POST":
        try:
            data = _read_form(form, ing["unit"])
            db.execute("UPDATE ingredients SET name = ?, min_stock = ? WHERE id = ?", (data["name"], data["min_stock"], id))
            if data["stock"] is not None:
                db.execute("UPDATE ingredients SET stock = ? WHERE id = ?", (data["stock"], id))
            if data["avg_cost"] is not None:
                db.execute("UPDATE ingredients SET avg_cost = ? WHERE id = ?", (data["avg_cost"], id))
            db.commit()
            flash("Item salvo.", "success")
            return redirect(url_for("ingredientes.index"))
        except IntegrityError:
            db.rollback()
            flash("Já existe um item com esse nome.", "error")
        except ValueError as e:
            db.rollback()
            flash(str(e), "error")
    history = db.execute("SELECT * FROM purchases WHERE ingredient_id = ? ORDER BY date DESC, id DESC LIMIT 8", (id,)).fetchall()
    used = db.execute(
        """SELECT r.id, r.name, ri.quantity FROM recipe_items ri JOIN recipes r ON r.id = ri.recipe_id
           WHERE ri.ingredient_id = ? ORDER BY lower(r.name)""", (id,)).fetchall()
    return _render_form(ing, form, history, used)


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    ing = services.get_ingredient(db, g.user["id"], id)
    if ing is None:
        abort(404)
    used = db.execute("SELECT COUNT(*) FROM recipe_items WHERE ingredient_id = ?", (id,)).fetchone()[0]
    if used:
        flash(f"“{ing['name']}” é usado em {used} receita(s). Remova das receitas antes de excluir.", "error")
        return redirect(url_for("ingredientes.edit", id=id))
    db.execute("DELETE FROM ingredients WHERE id = ?", (id,))
    db.commit()
    flash(f"“{ing['name']}” excluído. O histórico de compras e vendas foi mantido.", "success")
    return redirect(url_for("ingredientes.index"))

