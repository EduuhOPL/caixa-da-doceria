from flask import Blueprint, g, redirect, render_template, url_for

from . import services
from .db import get_db
from .utils import login_required, month_range

bp = Blueprint("main", __name__)


@bp.route("/")
def home():
    if g.user:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@bp.route("/painel")
@login_required
def dashboard():
    db = get_db()
    uid = g.user["id"]
    start, end = month_range()
    summary = services.period_summary(db, uid, start, end)
    recent_sales = db.execute(
        "SELECT * FROM sales WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT 6", (uid,)
    ).fetchall()
    counts = db.execute(
        """SELECT (SELECT COUNT(*) FROM ingredients WHERE user_id = :u) AS ingredients,
                  (SELECT COUNT(*) FROM recipes WHERE user_id = :u) AS recipes,
                  (SELECT COUNT(*) FROM sales WHERE user_id = :u) AS sales""",
        {"u": uid},
    ).fetchone()
    stock_value = db.execute(
        "SELECT COALESCE(SUM(MAX(stock, 0) * avg_cost), 0) FROM ingredients WHERE user_id = ?", (uid,)
    ).fetchone()[0]
    top_materials = services.material_consumption(db, uid, start, end)[:5]
    return render_template(
        "dashboard.html",
        start=start,
        end=end,
        s=summary,
        recent_sales=recent_sales,
        low=services.low_stock(db, uid),
        counts=counts,
        stock_value=stock_value,
        top_materials=top_materials,
        profit_of=services.sale_profit,
    )
