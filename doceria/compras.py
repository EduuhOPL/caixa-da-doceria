from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import BUY_UNITS, login_required, parse_date, parse_number, period_from_request, to_base

bp = Blueprint("compras", __name__, url_prefix="/compras")


@bp.route("/")
@login_required
def index():
    db, uid, p = get_db(), g.user["id"], period_from_request()
    rows = services.list_purchases(db, uid, p.start, p.end)
    return render_template("compras/list.html", rows=rows, period=p, total=sum(r["total_price"] for r in rows),
                           has_recipes=bool(services.list_recipes(db, uid)))


@bp.route("/nova", methods=("GET", "POST"))
@login_required
def create():
    db, uid = get_db(), g.user["id"]
    form = request.form
    ingredients = services.list_ingredients(db, uid)
    if request.method == "POST":
        try:
            ing = services.get_ingredient(db, uid, int(form.get("ingredient_id") or 0))
            if ing is None:
                raise ValueError("Selecione o item comprado.")
            quantity = parse_number(form.get("quantity"))
            price = parse_number(form.get("total_price"))
            if not quantity:
                raise ValueError("Informe a quantidade comprada.")
            if price is None:
                raise ValueError("Informe o valor pago.")
            packs = parse_number(form.get("packs"), 1) or 1
            qty_base = to_base(quantity, form.get("unit") or ing["unit"], ing["unit"]) * packs
            services.register_purchase(db, uid, ing["id"], qty_base, price, parse_date(form.get("date")),
                                       form.get("supplier", "").strip() or None, form.get("notes", "").strip() or None)
            db.commit()
            flash(f"Compra de {ing['name']} registrada. Estoque atualizado.", "success")
            if form.get("again"):
                return redirect(url_for("compras.create"))
            return redirect(url_for("compras.index"))
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")
    return render_template("compras/form.html", ingredients=ingredients, form=form, units_for=BUY_UNITS,
                           selected=request.args.get("ingrediente", type=int))


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    try:
        services.delete_purchase(db, g.user["id"], id)
        db.commit()
        flash("Compra excluída. A quantidade saiu do estoque.", "success")
    except services.BusinessError as e:
        db.rollback()
        flash(str(e), "error")
    return redirect(url_for("compras.index"))
