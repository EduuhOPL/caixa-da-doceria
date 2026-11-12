import csv
import io

from flask import Blueprint, Response, flash, g, render_template, request

from . import services
from .db import get_db
from .utils import date_br, login_required, num, parse_number, period_from_request, qty

bp = Blueprint("relatorios", __name__, url_prefix="/relatorios")


@bp.route("/")
@login_required
def index():
    db = get_db()
    uid = g.user["id"]
    start, end = period_from_request()
    materials = services.material_consumption(db, uid, start, end)
    return render_template(
        "relatorios/index.html",
        start=start,
        end=end,
        s=services.period_summary(db, uid, start, end),
        materials=materials,
        material_total=sum(m["cost"] for m in materials),
        by_recipe=services.consumption_by_recipe(db, uid, start, end),
        purchases=services.purchases_by_ingredient(db, uid, start, end),
    )


@bp.route("/consumo.csv")
@login_required
def consumption_csv():
    db = get_db()
    start, end = period_from_request()
    rows = services.material_consumption(db, g.user["id"], start, end)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([f"Consumo de materiais de {date_br(start)} a {date_br(end)}"])
    w.writerow(["Material", "Quantidade usada", "Custo do que foi usado (R$)",
                "Quantidade comprada no período", "Gasto em compras no período (R$)"])
    for r in rows:
        w.writerow([r["name"], qty(r["quantity"], r["unit"]), num(r["cost"], 2),
                    qty(r["bought_qty"], r["unit"]), num(r["bought_spent"], 2)])
    return Response(
        "﻿" + buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=consumo_{start}_{end}.csv"},
    )


@bp.route("/vendas.csv")
@login_required
def sales_csv():
    db = get_db()
    start, end = period_from_request()
    rows = db.execute(
        "SELECT * FROM sales WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date",
        (g.user["id"], start, end),
    ).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Data", "Produto", "Cliente", "Receitas feitas", "Valor cobrado (R$)",
                "Custo material (R$)", "Outros custos (R$)", "Lucro (R$)"])
    for r in rows:
        w.writerow([date_br(r["date"]), r["recipe_name"], r["customer"] or "", num(r["batches"]),
                    num(r["price_charged"]), num(r["material_cost"]), num(r["other_costs"]),
                    num(services.sale_profit(r))])
    return Response(
        "﻿" + buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=vendas_{start}_{end}.csv"},
    )


@bp.route("/planejar")
@login_required
def plan():
    """Simula várias receitas e mostra o material necessário x estoque (lista de compras)."""
    db = get_db()
    uid = g.user["id"]
    recipes = db.execute(
        "SELECT * FROM recipes WHERE user_id = ? ORDER BY name COLLATE NOCASE", (uid,)
    ).fetchall()
    rows = []
    plan_items = []
    for recipe_id, batches in zip(request.args.getlist("receita"), request.args.getlist("qtd")):
        rows.append({"recipe_id": recipe_id, "qtd": batches})
        if not recipe_id:
            continue
        try:
            b = parse_number(batches, 0)
        except ValueError:
            b = 0
        if b > 0:
            plan_items.append((int(recipe_id), b))
    result = None
    if plan_items:
        try:
            result = services.plan_production(db, uid, plan_items)
        except services.BusinessError as e:
            flash(str(e), "error")
    return render_template("relatorios/planejar.html", recipes=recipes, rows=rows, result=result)
