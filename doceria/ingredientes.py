import sqlite3

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import BASE_UNITS, UNITS_FOR_BASE, login_required, parse_number, to_base

bp = Blueprint("ingredientes", __name__, url_prefix="/ingredientes")


def _read_form(form, base_unit):
    """Lê o formulário de ingrediente e devolve valores já na unidade base."""
    data = {"name": form.get("name", "").strip()}
    if not data["name"]:
        raise ValueError("Informe o nome do ingrediente.")
    min_stock = parse_number(form.get("min_stock"), 0)
    data["min_stock"] = to_base(min_stock, form.get("min_unit") or base_unit, base_unit)

    stock = parse_number(form.get("stock"), None, allow_negative=True)
    data["stock"] = None if stock is None else to_base(stock, form.get("stock_unit") or base_unit, base_unit)

    price = parse_number(form.get("ref_price"), None)
    ref_qty = parse_number(form.get("ref_qty"), None)
    data["avg_cost"] = None
    if price is not None:
        if not ref_qty:
            raise ValueError("Informe a quantidade da embalagem para calcular o custo.")
        data["avg_cost"] = price / to_base(ref_qty, form.get("ref_unit") or base_unit, base_unit)
    return data


@bp.route("/")
@login_required
def index():
    db = get_db()
    q = request.args.get("q", "").strip()
    sql = """SELECT i.*,
                    (SELECT COUNT(*) FROM recipe_items ri WHERE ri.ingredient_id = i.id) AS used_in
             FROM ingredients i WHERE i.user_id = ?"""
    params = [g.user["id"]]
    if q:
        sql += " AND i.name LIKE ?"
        params.append(f"%{q}%")
    rows = db.execute(sql + " ORDER BY i.name COLLATE NOCASE", params).fetchall()
    total = sum(max(r["stock"], 0) * r["avg_cost"] for r in rows)
    return render_template("ingredientes/list.html", rows=rows, q=q, total=total)


@bp.route("/novo", methods=("GET", "POST"))
@login_required
def create():
    form = request.form
    if request.method == "POST":
        base_unit = form.get("unit")
        try:
            if base_unit not in BASE_UNITS:
                raise ValueError("Escolha a unidade de medida.")
            data = _read_form(form, base_unit)
            db = get_db()
            db.execute(
                """INSERT INTO ingredients (user_id, name, unit, stock, avg_cost, min_stock)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (g.user["id"], data["name"], base_unit, data["stock"] or 0,
                 data["avg_cost"] or 0, data["min_stock"]),
            )
            db.commit()
            flash(f"Ingrediente “{data['name']}” cadastrado.", "success")
            if form.get("again"):
                return redirect(url_for("ingredientes.create"))
            return redirect(url_for("ingredientes.index"))
        except sqlite3.IntegrityError:
            flash("Você já tem um ingrediente com esse nome.", "error")
        except ValueError as e:
            flash(str(e), "error")
    return render_template(
        "ingredientes/form.html", ing=None, form=form, base_units=BASE_UNITS, units_for=UNITS_FOR_BASE
    )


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
            db.execute(
                "UPDATE ingredients SET name = ?, min_stock = ? WHERE id = ?",
                (data["name"], data["min_stock"], id),
            )
            if data["stock"] is not None:
                db.execute("UPDATE ingredients SET stock = ? WHERE id = ?", (data["stock"], id))
            if data["avg_cost"] is not None:
                db.execute("UPDATE ingredients SET avg_cost = ? WHERE id = ?", (data["avg_cost"], id))
            db.commit()
            flash("Ingrediente atualizado.", "success")
            return redirect(url_for("ingredientes.index"))
        except sqlite3.IntegrityError:
            flash("Você já tem um ingrediente com esse nome.", "error")
        except ValueError as e:
            flash(str(e), "error")
    history = db.execute(
        "SELECT * FROM purchases WHERE ingredient_id = ? ORDER BY date DESC, id DESC LIMIT 10", (id,)
    ).fetchall()
    used = db.execute(
        """SELECT r.id, r.name, ri.quantity FROM recipe_items ri JOIN recipes r ON r.id = ri.recipe_id
           WHERE ri.ingredient_id = ? ORDER BY r.name""",
        (id,),
    ).fetchall()
    return render_template(
        "ingredientes/form.html", ing=ing, form=form, base_units=BASE_UNITS,
        units_for=UNITS_FOR_BASE, history=history, used=used,
    )


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    ing = services.get_ingredient(db, g.user["id"], id)
    if ing is None:
        abort(404)
    used = db.execute("SELECT COUNT(*) FROM recipe_items WHERE ingredient_id = ?", (id,)).fetchone()[0]
    if used:
        flash(f"“{ing['name']}” é usado em {used} receita(s). Tire-o das receitas antes de excluir.", "error")
        return redirect(url_for("ingredientes.index"))
    db.execute("DELETE FROM ingredients WHERE id = ?", (id,))
    db.commit()
    flash(f"“{ing['name']}” excluído. O histórico de compras e vendas foi mantido.", "success")
    return redirect(url_for("ingredientes.index"))
