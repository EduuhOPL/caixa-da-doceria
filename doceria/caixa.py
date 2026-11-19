"""Financeiro: resultado do período, material usado, lucro por receita e movimentações do caixa."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import login_required, parse_date, parse_number, period_from_request

bp = Blueprint("caixa", __name__, url_prefix="/financeiro")

CATEGORIES_OUT = ["Gás", "Energia", "Água", "Aluguel", "Embalagens", "Entrega", "Equipamentos", "Taxas", "Outros"]
CATEGORIES_IN = ["Sinal de encomenda", "Outras entradas"]


@bp.route("/")
@login_required
def index():
    db, uid, p = get_db(), g.user["id"], period_from_request()
    movements = services.cash_movements(db, uid, p.start, p.end)
    materials = services.material_consumption(db, uid, p.start, p.end)
    show_all = request.args.get("tudo") == "1"
    return render_template(
        "caixa/index.html", period=p, s=services.period_summary(db, uid, p.start, p.end),
        movements=movements if show_all else movements[:12], hidden=0 if show_all else max(len(movements) - 12, 0),
        materials=materials, material_total=sum(m["cost"] for m in materials),
        material_bought=sum(m["bought_spent"] for m in materials),
        by_recipe=services.consumption_by_recipe(db, uid, p.start, p.end),
        stock_value=services.stock_value(db, uid),
    )


@bp.route("/lancar", methods=("GET", "POST"))
@login_required
def create():
    form = request.form
    if request.method == "POST":
        db = get_db()
        try:
            kind = form.get("kind")
            if kind not in ("entrada", "saida"):
                raise ValueError("Escolha se é despesa ou entrada.")
            description = form.get("description", "").strip()
            if not description:
                raise ValueError("Informe a descrição.")
            amount = parse_number(form.get("amount"))
            if not amount:
                raise ValueError("Informe o valor.")
            db.execute(
                "INSERT INTO cash_entries (user_id, date, kind, category, description, amount) VALUES (?, ?, ?, ?, ?, ?)",
                (g.user["id"], parse_date(form.get("date")), kind, form.get("category") or "Outros", description, amount),
            )
            db.commit()
            flash("Lançamento salvo.", "success")
            return redirect(url_for("caixa.index"))
        except ValueError as e:
            db.rollback()
            flash(str(e), "error")
    return render_template("caixa/form.html", form=form, categories_out=CATEGORIES_OUT, categories_in=CATEGORIES_IN)


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    if db.execute("SELECT id FROM cash_entries WHERE id = ? AND user_id = ?", (id, g.user["id"])).fetchone() is None:
        abort(404)
    db.execute("DELETE FROM cash_entries WHERE id = ?", (id,))
    db.commit()
    flash("Lançamento excluído.", "success")
    return redirect(url_for("caixa.index"))
