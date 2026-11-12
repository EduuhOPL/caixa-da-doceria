from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import services
from .db import get_db
from .utils import login_required, parse_date, parse_number, period_from_request

bp = Blueprint("caixa", __name__, url_prefix="/caixa")

CATEGORIES_OUT = ["Gás", "Energia", "Água", "Aluguel", "Embalagens", "Transporte/Entrega",
                  "Equipamentos", "Taxas/Impostos", "Divulgação", "Outros"]
CATEGORIES_IN = ["Venda avulsa", "Sinal de encomenda", "Aporte", "Outros"]


@bp.route("/", methods=("GET", "POST"))
@login_required
def index():
    db = get_db()
    uid = g.user["id"]
    form = request.form
    if request.method == "POST":
        try:
            kind = form.get("kind")
            if kind not in ("entrada", "saida"):
                raise ValueError("Escolha se é entrada ou saída.")
            description = form.get("description", "").strip()
            if not description:
                raise ValueError("Descreva o lançamento.")
            amount = parse_number(form.get("amount"))
            if not amount:
                raise ValueError("Informe o valor.")
            db.execute(
                """INSERT INTO cash_entries (user_id, date, kind, category, description, amount)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (uid, parse_date(form.get("date")), kind, form.get("category") or "Outros",
                 description, amount),
            )
            db.commit()
            flash("Lançamento registrado no caixa.", "success")
            return redirect(url_for("caixa.index"))
        except ValueError as e:
            flash(str(e), "error")

    start, end = period_from_request()
    movements = services.cash_movements(db, uid, start, end)
    summary = services.period_summary(db, uid, start, end)
    by_category = {}
    for m in movements:
        if m["kind"] == "saida":
            by_category[m["category"]] = by_category.get(m["category"], 0) + m["amount"]
    by_category = sorted(by_category.items(), key=lambda kv: -kv[1])
    return render_template(
        "caixa/index.html", movements=movements, s=summary, start=start, end=end, form=form,
        by_category=by_category, categories_out=CATEGORIES_OUT, categories_in=CATEGORIES_IN,
    )


@bp.route("/<int:id>/excluir", methods=("POST",))
@login_required
def delete(id):
    db = get_db()
    row = db.execute(
        "SELECT id FROM cash_entries WHERE id = ? AND user_id = ?", (id, g.user["id"])
    ).fetchone()
    if row is None:
        abort(404)
    db.execute("DELETE FROM cash_entries WHERE id = ?", (id,))
    db.commit()
    flash("Lançamento excluído.", "success")
    return redirect(url_for("caixa.index"))
