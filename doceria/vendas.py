from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import brl, login_required, parse_date, parse_number, period_from_request

bp = Blueprint("vendas", __name__, url_prefix="/vendas")


@bp.route("/")
@login_required
def index():
    db, uid, p = get_db(), g.user["id"], period_from_request()
    only_loss = request.args.get("prejuizo") == "1"
    return render_template(
        "vendas/list.html", period=p, only_loss=only_loss,
        rows=services.list_sales(db, uid, p.start, p.end, only_loss=only_loss),
        s=services.period_summary(db, uid, p.start, p.end),
        profit_of=services.sale_profit, qty_label=services.sale_qty_label,
    )


@bp.route("/nova", methods=("GET", "POST"))
@login_required
def create():
    db, uid = get_db(), g.user["id"]
    form = request.form
    recipes = services.list_recipes(db, uid)
    if not recipes:
        flash("Cadastre uma receita antes de registrar vendas.", "info")
        return redirect(url_for("receitas.index"))
    if request.method == "POST":
        try:
            recipe = services.get_recipe(db, uid, int(form.get("recipe_id") or 0))
            if recipe is None:
                raise ValueError("Selecione o produto vendido.")
            if form.get("batches"):
                batches = parse_number(form.get("batches"))
            else:
                amount = parse_number(form.get("quantity"))
                if not amount:
                    raise ValueError("Informe a quantidade vendida.")
                batches = services.batches_from_amount(recipe, amount, form.get("mode", "u"))
            price = parse_number(form.get("price_charged"))
            if price is None:
                raise ValueError("Informe o valor cobrado.")
            sale_id = services.register_sale(
                db, uid, recipe["id"], batches=batches or 0, price_charged=price,
                date=parse_date(form.get("date")),
                customer=form.get("customer", "").strip() or None,
                other_costs=parse_number(form.get("other_costs"), None),
                deduct_stock=bool(form.get("deduct_stock")),
                notes=form.get("notes", "").strip() or None,
            )
            db.commit()
            sale = services.get_sale(db, uid, sale_id)
            profit = services.sale_profit(sale)
            if profit >= 0:
                flash(f"Venda registrada. Lucro de {brl(profit)}.", "success")
            else:
                flash(f"Venda registrada com prejuízo de {brl(-profit)}.", "error")
            return redirect(url_for("vendas.detail", id=sale_id))
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")
    return render_template("vendas/form.html", recipes=recipes, form=form,
                           selected=request.args.get("receita", type=int))


@bp.route("/<int:id>")
@login_required
def detail(id):
    db = get_db()
    sale = services.get_sale(db, g.user["id"], id)
    if sale is None:
        abort(404)
    items = db.execute("SELECT * FROM sale_items WHERE sale_id = ? ORDER BY cost DESC", (id,)).fetchall()
    return render_template("vendas/detail.html", sale=sale, items=items,
                           profit=services.sale_profit(sale), qty_label=services.sale_qty_label)


@bp.route("/<int:id>/preco", methods=("POST",))
@login_required
def update_price(id):
    """Corrige o valor cobrado / custos extras depois da venda."""
    db = get_db()
    sale = services.get_sale(db, g.user["id"], id)
    if sale is None:
        abort(404)
    try:
        price = parse_number(request.form.get("price_charged"), sale["price_charged"])
        other = parse_number(request.form.get("other_costs"), sale["other_costs"])
        db.execute("UPDATE sales SET price_charged = ?, other_costs = ? WHERE id = ?", (price, other, id))
        db.commit()
        flash("Venda corrigida.", "success")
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
        flash("Venda excluída. Os ingredientes voltaram ao estoque.", "success")
    except services.BusinessError as e:
        db.rollback()
        flash(str(e), "error")
    return redirect(url_for("vendas.index"))
