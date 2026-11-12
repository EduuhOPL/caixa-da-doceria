"""Funções auxiliares: números em formato brasileiro, unidades, login e CSRF."""
import calendar
import re
import functools
import secrets
from datetime import date

from flask import abort, flash, g, redirect, request, session, url_for

# --------------------------------------------------------------------------- #
# Unidades
# Cada ingrediente tem uma unidade base (g, ml ou un). Nos formulários a pessoa
# pode digitar em kg, L ou dúzia e o sistema converte.
# --------------------------------------------------------------------------- #
BASE_UNITS = {
    "g": "gramas (g)",
    "ml": "mililitros (ml)",
    "un": "unidades (un)",
}

INPUT_UNITS = {
    "g": ("g", 1),
    "kg": ("g", 1000),
    "ml": ("ml", 1),
    "L": ("ml", 1000),
    "un": ("un", 1),
    "dz": ("un", 12),
}

UNITS_FOR_BASE = {
    "g": ["g", "kg"],
    "ml": ["ml", "L"],
    "un": ["un", "dz"],
}

# unidade "grande" usada para exibir preço (R$/kg, R$/L, R$/un)
PRICE_UNIT = {"g": ("kg", 1000), "ml": ("L", 1000), "un": ("un", 1)}


def to_base(quantity, input_unit, base_unit):
    """Converte uma quantidade digitada (ex.: 1,5 kg) para a unidade base."""
    if input_unit not in INPUT_UNITS:
        raise ValueError("Unidade inválida.")
    target, factor = INPUT_UNITS[input_unit]
    if target != base_unit:
        raise ValueError(
            f"Unidade '{input_unit}' não combina com ingrediente medido em '{base_unit}'."
        )
    return quantity * factor


def parse_number(value, default=None, allow_negative=False):
    """Aceita '1.234,56', '1234,56', '1234.56', 'R$ 10' e devolve float."""
    if value is None:
        return default
    text = str(value).strip().replace("R$", "").replace(" ", "")
    if text == "":
        return default
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", text):
        text = text.replace(".", "")  # "1.500" = mil e quinhentos
    try:
        number = float(text)
    except ValueError:
        raise ValueError(f"Número inválido: {value}")
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError(f"Número inválido: {value}")
    if number < 0 and not allow_negative:
        raise ValueError("O valor não pode ser negativo.")
    return number


def parse_date(value, default=None):
    if not value:
        return default or date.today().isoformat()
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("Data inválida.")


# --------------------------------------------------------------------------- #
# Formatação (filtros do Jinja)
# --------------------------------------------------------------------------- #
def _br_number(value, decimals):
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def brl(value):
    value = value or 0
    sign = "-" if value < 0 else ""
    return f"{sign}R$ {_br_number(abs(value), 2)}"


def num(value, decimals=2):
    value = value or 0
    text = _br_number(value, decimals)
    if "," in text:
        text = text.rstrip("0").rstrip(",")
    return text or "0"


def inum(value):
    """Número para preencher campos de formulário (sem separador de milhar)."""
    if value is None:
        return ""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def qty(value, unit):
    """Mostra quantidade de forma amigável: 1500 g -> 1,5 kg."""
    value = value or 0
    if unit in ("g", "ml") and abs(value) >= 1000:
        big = "kg" if unit == "g" else "L"
        return f"{num(value / 1000, 3)} {big}"
    return f"{num(value, 2)} {unit}"


def unit_price(avg_cost, unit):
    big, factor = PRICE_UNIT.get(unit, (unit, 1))
    return f"{brl((avg_cost or 0) * factor)}/{big}"


def date_br(value):
    if not value:
        return ""
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return value


def pct(value):
    if value is None:
        return "—"
    return f"{num(value, 1)}%"


def register_filters(app):
    app.jinja_env.filters["brl"] = brl
    app.jinja_env.filters["num"] = num
    app.jinja_env.filters["qty"] = qty
    app.jinja_env.filters["inum"] = inum
    app.jinja_env.filters["unit_price"] = unit_price
    app.jinja_env.filters["date_br"] = date_br
    app.jinja_env.filters["pct"] = pct


# --------------------------------------------------------------------------- #
# Períodos
# --------------------------------------------------------------------------- #
def month_range(today=None):
    today = today or date.today()
    last = calendar.monthrange(today.year, today.month)[1]
    return date(today.year, today.month, 1).isoformat(), date(today.year, today.month, last).isoformat()


def period_from_request():
    """Lê ?inicio=&fim= da URL; padrão = mês atual."""
    start_default, end_default = month_range()
    try:
        start = parse_date(request.args.get("inicio"), start_default)
        end = parse_date(request.args.get("fim"), end_default)
    except ValueError:
        start, end = start_default, end_default
    if start > end:
        start, end = end, start
    return start, end


# --------------------------------------------------------------------------- #
# Login e CSRF
# --------------------------------------------------------------------------- #
def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Entre na sua conta para continuar.", "info")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def check_csrf():
    if request.method == "POST":
        token = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
        if not token or token != session.get("_csrf"):
            abort(400, "Formulário expirado. Recarregue a página e tente de novo.")
