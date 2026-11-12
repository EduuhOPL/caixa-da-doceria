from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import brl, login_required, parse_date, parse_number, period_from_request

bp = Blueprint("vendas", __name__, url_prefix="/vendas")


@bp.route("/")
@login_required
def index():
    db = get_db()
    uid = g.user["id"]
    start, end = period_from_request()
    only_loss = request.args.get("prejuizo") == "1"
    sql = "SELECT * FROM sales WHERE user_id = ? AND date BETWEEN ? AND ?"
    if only_loss:
        sql += " AND price_charged < material_cost + other_costs"
    rows = db.execute(sql + " ORDER BY date DESC, id DESC", (uid, start, end)).fetchall()
    summary = services.period_summary(db, uid, start, end)
    return render_template(
        "vendas/list.html", rows=rows, start=start, end=end, s=summary,
        only_loss=only_loss, profit_of=services.sale_profit,
    )


@bp.route("/nova", methods=("GET", "POST"))
@login_required
def create():
    db = get_db()
    uid = g.user["id"]
    form = request.form
    if request.method == "POST":
        try:
            recipe_id = int(form.get("recipe_id") or 0)
            if services.get_recipe(db, uid, recipe_id) is None:
                raise ValueError("Escolha o que foi vendido (a receita).")
            price = parse_number(form.get("price_charged"))
            if price is None:
                raise ValueError("Informe o valor que você cobrou.")
            other = parse_number(form.get("other_costs"), None)
            sale_id = services.register_sale(
                db, uid, recipe_id,
                batches=parse_number(form.get("batches"), 1) or 1,
                price_charged=price,
                date=parse_date(form.get("date")),
                customer=form.get("customer", "").strip() or None,
                other_costs=other,
                deduct_stock=bool(form.get("deduct_stock")),
                notes=form.get("notes", "").strip() or None,
            )
            db.commit()
            sale = db.execute("SELECT * FROM sales WHERE id = ?", (sale_id,)).fetchone()
            profit = services.sale_profit(sale)
            if profit >= 0:
                flash(f"Venda registrada! Lucro de {brl(profit)}.", "success")
            else:
                flash(f"Venda registrada, mas deu PREJUÍZO de {brl(-profit)}. "
                      "Reveja o preço dessa receita.", "error")
            return redirect(url_for("vendas.detail", id=sale_id))
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")
    recipes = db.execute(
        "SELECT * FROM recipes WHERE user_id = ? ORDER BY name COLLATE NOCASE", (uid,)
    ).fetchall()
    return render_template(
        "vendas/form.html", recipes=recipes, form=form,
        selected=request.args.get("receita", type=int),
    )


@bp.route("/<int:id>")
@login_required
def detail(id):
    db = get_db()
    sale = db.execute(
        "SELECT * FROM sales WHERE id = ? AND user_id = ?", (id, g.user["id"])
    ).fetchone()
    if sale is None:
        abort(404)
    items = db.execute("SELECT * FROM sale_items WHERE sale_id = ? ORDER BY cost DESC", (id,)).fetchall()
    return render_template("vendas/detail.html", sale=sale, items=items, profit=services.sale_profit(sale))


@bp.route("/<int:id>/preco", methods=("POST",))
@login_required
def update_price(id):
    """Corrige o valor cobrado / outros custos depois da venda."""
    db = get_db()
    sale = db.execute(
        "SELECT * FROM sales WHERE id = ? AND user_id = ?", (id, g.user["id"])
    ).fetchone()
    if sale is None:
        abort(404)
    try:
        price = parse_number(request.form.get("price_charged"), sale["price_charged"])
        other = parse_number(request.form.get("other_costs"), sale["other_costs"])
        db.execute(
            "UPDATE sales SET price_charged = ?, other_costs = ? WHERE id = ?", (price, other, id)
        )
        db.commit()
        flash("Valores da venda atualizados.", "success")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("vendas.detail", id=id))


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    try:
        services.delete_sale(db, g.user["id"], id)
        db.commit()
        flash("Venda excluída. O material voltou para o estoque.", "success")
    except services.BusinessError as e:
        flash(str(e), "error")
    return redirect(url_for("vendas.index"))
