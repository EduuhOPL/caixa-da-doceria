from flask import Blueprint, g, redirect, render_template, url_for

from . import services
from .db import get_db
from .utils import current_month, login_required

bp = Blueprint("main", __name__)


@bp.route("/")
def home():
    return redirect(url_for("main.dashboard") if g.user else url_for("auth.login"))


@bp.route("/painel")
@login_required
def dashboard():
    db, uid, p = get_db(), g.user["id"], current_month()
    return render_template(
        "dashboard.html",
        period=p,
        s=services.period_summary(db, uid, p.start, p.end),
        recent_sales=services.list_sales(db, uid, limit=6),
        low=services.low_stock(db, uid),
        counts=services.counts(db, uid),
        profit_of=services.sale_profit,
        qty_label=services.sale_qty_label,
    )
