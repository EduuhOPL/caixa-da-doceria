"""Exportação de planilhas (CSV) e lista de compras."""
import csv
import io

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import date_br, login_required, num, parse_number, period_from_request, qty

bp = Blueprint("relatorios", __name__, url_prefix="/relatorios")


def _csv(rows, filename):
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows(rows)
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@bp.route("/")
@login_required
def index():
    """Os relatórios agora ficam na tela Financeiro."""
    return redirect(url_for("caixa.index", **request.args))


@bp.route("/consumo.csv")
@login_required
def consumption_csv():
    p = period_from_request()
    rows = [["Item", "Usado", "Custo do usado (R$)", "Comprado", "Valor comprado (R$)"]]
    for r in services.material_consumption(get_db(), g.user["id"], p.start, p.end):
        rows.append([r["name"], qty(r["quantity"], r["unit"]), num(r["cost"], 2),
                     qty(r["bought_qty"], r["unit"]), num(r["bought_spent"], 2)])
    return _csv(rows, f"material_{p.tag}.csv")


@bp.route("/vendas.csv")
@login_required
def sales_csv():
    p = period_from_request()
    rows = [["Data", "Produto", "Quantidade", "Cliente", "Valor (R$)", "Custo (R$)", "Lucro (R$)"]]
    for r in reversed(services.list_sales(get_db(), g.user["id"], p.start, p.end)):
        rows.append([date_br(r["date"]), r["recipe_name"], services.sale_qty_label(r), r["customer"] or "",
                     num(r["price_charged"]), num(r["material_cost"] + r["other_costs"]), num(services.sale_profit(r))])
    return _csv(rows, f"vendas_{p.tag}.csv")


@bp.route("/caixa.csv")
@login_required
def cash_csv():
    p = period_from_request()
    rows = [["Data", "Categoria", "Descrição", "Valor (R$)"]]
    for m in reversed(services.cash_movements(get_db(), g.user["id"], p.start, p.end)):
        rows.append([date_br(m["date"]), m["category"], m["description"],
                     num(m["amount"] if m["kind"] == "entrada" else -m["amount"])])
    return _csv(rows, f"caixa_{p.tag}.csv")


@bp.route("/planejar")
@login_required
def plan():
    """Lista de compras: material necessário para a produção planejada x estoque."""
    db, uid = get_db(), g.user["id"]
    recipes = services.list_recipes(db, uid)
    if not recipes:
        flash("Cadastre receitas para montar a lista de compras.", "info")
        return redirect(url_for("receitas.index"))
    rows, plan_items = [], []
    ids, amounts, modes = request.args.getlist("receita"), request.args.getlist("qtd"), request.args.getlist("modo")
    modes = modes + ["r"] * (len(ids) - len(modes))  # sem unidade informada = receitas inteiras
    for recipe_id, amount, mode in zip(ids, amounts, modes):
        rows.append({"recipe_id": recipe_id, "qtd": amount, "modo": mode})
        recipe = services.get_recipe(db, uid, int(recipe_id)) if recipe_id.isdigit() else None
        try:
            a = parse_number(amount, 0)
        except ValueError:
            a = 0
        if recipe and a > 0:
            plan_items.append((recipe["id"], services.batches_from_amount(recipe, a, mode)))
    result = services.plan_production(db, uid, plan_items) if plan_items else None
    if not rows:
        rows = [{}, {}]
    return render_template("relatorios/planejar.html", recipes=recipes, rows=rows, result=result,
                           submitted=bool(request.args))
