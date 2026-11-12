from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import UNITS_FOR_BASE, login_required, parse_date, parse_number, period_from_request, to_base

bp = Blueprint("compras", __name__, url_prefix="/compras")


@bp.route("/", methods=("GET", "POST"))
@login_required
def index():
    db = get_db()
    uid = g.user["id"]
    form = request.form
    if request.method == "POST":
        try:
            ing = services.get_ingredient(db, uid, int(form.get("ingredient_id") or 0))
            if ing is None:
                raise ValueError("Escolha o ingrediente comprado.")
            quantity = parse_number(form.get("quantity"))
            price = parse_number(form.get("total_price"))
            if not quantity:
                raise ValueError("Informe a quantidade comprada.")
            if price is None:
                raise ValueError("Informe quanto você pagou.")
            packs = parse_number(form.get("packs"), 1) or 1
            qty_base = to_base(quantity, form.get("unit") or ing["unit"], ing["unit"]) * packs
            services.register_purchase(
                db, uid, ing["id"], qty_base, price, parse_date(form.get("date")),
                form.get("supplier", "").strip() or None, form.get("notes", "").strip() or None,
            )
            db.commit()
            flash(f"Compra de {ing['name']} registrada e somada ao estoque.", "success")
            return redirect(url_for("compras.index", ingrediente=ing["id"]) if form.get("again")
                            else url_for("compras.index"))
        except (ValueError, services.BusinessError) as e:
            db.rollback()
            flash(str(e), "error")

    start, end = period_from_request()
    rows = db.execute(
        """SELECT * FROM purchases WHERE user_id = ? AND date BETWEEN ? AND ?
           ORDER BY date DESC, id DESC""",
        (uid, start, end),
    ).fetchall()
    ingredients = db.execute(
        "SELECT * FROM ingredients WHERE user_id = ? ORDER BY name COLLATE NOCASE", (uid,)
    ).fetchall()
    return render_template(
        "compras/list.html", rows=rows, ingredients=ingredients, start=start, end=end,
        total=sum(r["total_price"] for r in rows), units_for=UNITS_FOR_BASE, form=form,
        selected=request.args.get("ingrediente", type=int),
    )


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    try:
        services.delete_purchase(db, g.user["id"], id)
        db.commit()
        flash("Compra excluída e quantidade retirada do estoque.", "success")
    except services.BusinessError as e:
        flash(str(e), "error")
    return redirect(url_for("compras.index"))
