"""Funções auxiliares: números em formato brasileiro, unidades, período, ícones, login e CSRF."""
import calendar
import functools
import json
import os
import re
import secrets
from datetime import date
from urllib.parse import urlparse

from flask import abort, flash, g, redirect, request, session, url_for
from markupsafe import Markup, escape

# --------------------------------------------------------------------------- #
# Unidades
# Cada ingrediente tem uma unidade base (g, ml ou un). Nos formulários a pessoa
# pode digitar em kg, L ou dúzia e o sistema converte.
# --------------------------------------------------------------------------- #
BASE_UNITS = {"g": "Peso", "ml": "Líquido", "un": "Unidade"}

INPUT_UNITS = {
    "g": ("g", 1),
    "kg": ("g", 1000),
    "ml": ("ml", 1),
    "L": ("ml", 1000),
    "un": ("un", 1),
    "dz": ("un", 12),
}
UNIT_LABEL = {"g": "g", "kg": "kg", "ml": "ml", "L": "litros", "un": "unid.", "dz": "dúzias"}
BUY_UNITS = {"g": ["kg", "g"], "ml": ["L", "ml"], "un": ["un", "dz"]}   # compras: unidade grande primeiro
USE_UNITS = {"g": ["g", "kg"], "ml": ["ml", "L"], "un": ["un", "dz"]}   # receitas: unidade pequena primeiro
UNITS_FOR_BASE = USE_UNITS
BIG_UNIT = {"g": "kg", "ml": "L", "un": "un"}
PRICE_UNIT = {"g": ("kg", 1000), "ml": ("L", 1000), "un": ("unid.", 1)}
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
          "setembro", "outubro", "novembro", "dezembro"]
MON = ["jan.", "fev.", "mar.", "abr.", "mai.", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."]


def to_base(quantity, input_unit, base_unit):
    """Converte uma quantidade digitada (ex.: 1,5 kg) para a unidade base."""
    if input_unit not in INPUT_UNITS:
        raise ValueError("Unidade inválida.")
    target, factor = INPUT_UNITS[input_unit]
    if target != base_unit:
        raise ValueError(f"Unidade '{input_unit}' não combina com item medido em '{base_unit}'.")
    return quantity * factor


MAX_NUMBER = 1_000_000_000


def parse_number(value, default=None, allow_negative=False):
    """Aceita '1.234,56', '1234,56', '1234.56', '1.500', 'R$ 10' e devolve float."""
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
    if abs(number) > MAX_NUMBER:
        raise ValueError("Valor grande demais.")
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
    sign = "-" if value < -0.004 else ""
    return f"{sign}R$ {_br_number(abs(value), 2)}"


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
    """Quantidade amigável: 1500 g -> 1,5 kg; 12 un -> 12 unid."""
    value = value or 0
    if unit == "g" and abs(value) >= 1000:
        return f"{num(value / 1000, 2)} kg"
    if unit == "ml" and abs(value) >= 1000:
        return f"{num(value / 1000, 2)} L"
    if unit == "un":
        return f"{num(value, 1)} unid."
    return f"{num(value, 1)} {unit}"


def unit_price(avg_cost, unit):
    big, factor = PRICE_UNIT.get(unit, (unit, 1))
    return f"{brl((avg_cost or 0) * factor)}/{big}"


def _as_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def date_br(value):
    d = _as_date(value)
    return d.strftime("%d/%m/%Y") if d else (value or "")


def dshort(value):
    d = _as_date(value)
    return f"{d.day} {MON[d.month - 1]}" if d else ""


def pct(value):
    if value is None:
        return "-"
    return f"{num(value, 1)}%"


def money(value):
    """Valor com classe vermelha quando negativo (para tabelas)."""
    cls = ' class="neg"' if (value or 0) < -0.004 else ""
    return Markup(f"<span{cls}>{escape(brl(value))}</span>")


def plural(n, one, many):
    return one if abs(n or 0) == 1 else many


def register_filters(app):
    for f in (brl, num, inum, qty, unit_price, date_br, dshort, pct, money):
        app.jinja_env.filters[f.__name__] = f
    app.jinja_env.globals.update(plural=plural, icon=icon, UNIT_LABEL=UNIT_LABEL, MONTHS=MONTHS)


# --------------------------------------------------------------------------- #
# Ícones (Phosphor Icons, MIT) embutidos como SVG
# --------------------------------------------------------------------------- #
_ICONS = {}


def load_icons(app):
    path = os.path.join(app.static_folder, "icons", "phosphor.json")
    with open(path, encoding="utf8") as f:
        _ICONS.update(json.load(f))


def icon(name, cls=""):
    return Markup(
        f'<svg class="ic{" " + cls if cls else ""}" viewBox="0 0 256 256" fill="currentColor" aria-hidden="true">'
        f"{_ICONS.get(name, '')}</svg>"
    )


# --------------------------------------------------------------------------- #
# Período (mês ou ano)
# --------------------------------------------------------------------------- #
class Period:
    def __init__(self, year, month=None, start=None, end=None):
        self.year, self.month = year, month
        if start and end:
            self.start, self.end, self.custom = start, end, True
        elif month:
            last = calendar.monthrange(year, month)[1]
            self.start, self.end, self.custom = date(year, month, 1).isoformat(), date(year, month, last).isoformat(), False
        else:
            self.start, self.end, self.custom = f"{year}-01-01", f"{year}-12-31", False

    @property
    def is_year(self):
        return self.month is None and not self.custom

    @property
    def label(self):
        if self.custom:
            return f"{date_br(self.start)} a {date_br(self.end)}"
        return f"{MONTHS[self.month - 1]} {self.year}" if self.month else str(self.year)

    @property
    def name(self):
        if self.custom:
            return f"{date_br(self.start)} a {date_br(self.end)}"
        return f"{MONTHS[self.month - 1]} de {self.year}" if self.month else str(self.year)

    @property
    def tag(self):
        return f"{self.year}-{self.month:02d}" if self.month else str(self.year)

    def args(self):
        if self.custom:
            return {"inicio": self.start, "fim": self.end}
        return {"mes": self.tag} if self.month else {"ano": str(self.year)}

    def prev_args(self):
        if self.month:
            y, m = (self.year - 1, 12) if self.month == 1 else (self.year, self.month - 1)
            return {"mes": f"{y}-{m:02d}"}
        return {"ano": str(self.year - 1)}

    def next_args(self):
        if self.month:
            y, m = (self.year + 1, 1) if self.month == 12 else (self.year, self.month + 1)
            return {"mes": f"{y}-{m:02d}"}
        return {"ano": str(self.year + 1)}

    def month_args(self):
        today = date.today()
        m = self.month or (today.month if self.year == today.year else 1)
        return {"mes": f"{self.year}-{m:02d}"}

    def year_args(self):
        return {"ano": str(self.year)}


def current_month():
    t = date.today()
    return Period(t.year, t.month)


def period_from_request():
    """Lê ?mes=AAAA-MM, ?ano=AAAA ou ?inicio=&fim=; padrão = mês atual."""
    args = request.args
    try:
        if args.get("mes"):
            y, m = args["mes"].split("-")
            return Period(int(y), int(m)) if 1 <= int(m) <= 12 else current_month()
        if args.get("ano"):
            return Period(int(args["ano"]))
        if args.get("inicio") and args.get("fim"):
            a, b = parse_date(args["inicio"]), parse_date(args["fim"])
            a, b = min(a, b), max(a, b)
            return Period(int(a[:4]), None, a, b)
    except (ValueError, KeyError):
        pass
    return current_month()


def month_range(today=None):
    today = today or date.today()
    p = Period(today.year, today.month)
    return p.start, p.end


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
        expected = session.get("_csrf")
        if not token or not expected or not secrets.compare_digest(str(token), str(expected)):
            abort(400, "Formulário expirado. Recarregue a página e tente de novo.")


def safe_next(default):
    """Endereço de retorno após o login: só caminhos do próprio site (nada de //outro.site ou /\\outro.site)."""
    nxt = request.args.get("next") or request.form.get("next") or ""
    if not nxt.startswith("/") or nxt.startswith("//") or "\\" in nxt or any(ord(c) < 32 for c in nxt):
        return default
    parts = urlparse(nxt)
    if parts.scheme or parts.netloc:
        return default
    return nxt


# --------------------------------------------------------------------------- #
# Senhas
# --------------------------------------------------------------------------- #
MIN_PASSWORD = 8
MAX_PASSWORD = 128
COMMON_PASSWORDS = {
    "12345678", "123456789", "1234567890", "11111111", "00000000", "87654321", "password", "password1",
    "senha123", "senha1234", "senhasenha", "qwertyui", "qwerty123", "abc12345", "abcd1234", "admin123",
    "mudar123", "brasil123", "iloveyou", "doceria1", "doceria123", "docinhos1", "bolo1234",
}


def validate_password(password, email=""):
    """Devolve uma mensagem de erro (ou None se a senha for aceitável)."""
    if len(password) < MIN_PASSWORD:
        return f"A senha precisa ter pelo menos {MIN_PASSWORD} caracteres."
    if len(password) > MAX_PASSWORD:
        return f"A senha pode ter no máximo {MAX_PASSWORD} caracteres."
    low = password.lower()
    if low in COMMON_PASSWORDS or len(set(low)) < 3 or (email and low == email.lower()):
        return "Essa senha é fácil de adivinhar. Escolha outra, com letras e números."
    return None
