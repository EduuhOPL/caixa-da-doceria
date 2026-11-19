import hashlib
import os
import time

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .utils import MAX_PASSWORD, login_required, safe_next, validate_password

bp = Blueprint("auth", __name__)

# Limite de tentativas de entrada (guardado no banco: na Vercel cada acesso é uma função separada)
MAX_FAILS_PER_EMAIL = 5
MAX_FAILS_PER_IP = 20
LOCK_SECONDS = 15 * 60
_DUMMY_HASH = None


def registration_open():
    """Cadastro aberto só enquanto não existe nenhuma conta (a primeira pessoa a entrar cria a dela).
    Depois fecha sozinho. Para reabrir: variável ALLOW_REGISTRATION=1."""
    if current_app.config.get("ALLOW_REGISTRATION"):
        return True
    return get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


@bp.app_context_processor
def inject_registration():
    return {"registration_open": registration_open}


def password_fingerprint(password_hash):
    """Impressão da senha atual: se a senha mudar, as sessões antigas deixam de valer."""
    return hashlib.sha256((current_app.config["SECRET_KEY"] + password_hash).encode()).hexdigest()[:24]


def start_session(user_id, password_hash):
    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    session["pwv"] = password_fingerprint(password_hash)


def client_ip():
    if os.environ.get("VERCEL"):  # na Vercel o endereço real vem neste cabeçalho (o cliente não consegue forjá-lo)
        forwarded = request.headers.get("x-vercel-forwarded-for") or request.headers.get("x-forwarded-for") or ""
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.remote_addr or "?")[:64]


def too_many_attempts(db, email, ip):
    since = time.time() - LOCK_SECONDS
    by_email = db.execute("SELECT COUNT(*) FROM login_attempts WHERE email = ? AND at > ?", (email, since)).fetchone()[0]
    by_ip = db.execute("SELECT COUNT(*) FROM login_attempts WHERE ip = ? AND at > ?", (ip, since)).fetchone()[0]
    return by_email >= MAX_FAILS_PER_EMAIL or by_ip >= MAX_FAILS_PER_IP


def record_failure(db, email, ip):
    now = time.time()
    db.execute("INSERT INTO login_attempts (email, ip, at) VALUES (?, ?, ?)", (email, ip, now))
    db.execute("DELETE FROM login_attempts WHERE at < ?", (now - 24 * 3600,))
    db.commit()


def dummy_hash():
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = generate_password_hash("senha-que-nao-existe")
    return _DUMMY_HASH


@bp.route("/cadastro", methods=("GET", "POST"))
def register():
    if g.user:
        return redirect(url_for("main.dashboard"))
    if not registration_open():
        flash("O cadastro está fechado. Entre com a sua conta.", "info")
        return redirect(url_for("auth.login"))
    form = request.form
    if request.method == "POST":
        name = form.get("name", "").strip()[:120]
        email = form.get("email", "").strip().lower()[:254]
        business = form.get("business_name", "").strip()[:120]
        password = form.get("password", "")
        error = None
        if not name:
            error = "Informe seu nome."
        elif "@" not in email:
            error = "Informe um e-mail válido."
        elif validate_password(password, email):
            error = validate_password(password, email)
        elif password != form.get("confirm", ""):
            error = "As senhas não conferem."
        if error is None:
            db = get_db()
            if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                error = "Já existe uma conta com esse e-mail."
            else:
                pw_hash = generate_password_hash(password)
                cur = db.execute(
                    "INSERT INTO users (name, email, business_name, password_hash) VALUES (?, ?, ?, ?)",
                    (name, email, business or None, pw_hash),
                )
                db.commit()
                start_session(cur.lastrowid, pw_hash)
                flash("Conta criada. Comece cadastrando os itens do seu estoque.", "success")
                return redirect(url_for("ingredientes.index"))
        flash(error, "error")
    return render_template("auth/register.html", form=form)


@bp.route("/entrar", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        db = get_db()
        email = request.form.get("email", "").strip().lower()[:254]
        password = request.form.get("password", "")[:MAX_PASSWORD]
        ip = client_ip()
        if too_many_attempts(db, email, ip):
            flash("Muitas tentativas de entrada. Aguarde 15 minutos e tente de novo.", "error")
            return render_template("auth/login.html"), 429
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        # Compara a senha mesmo quando o e-mail não existe, para o tempo de resposta não revelar quem tem conta
        ok = check_password_hash(user["password_hash"] if user else dummy_hash(), password)
        if user is None or not ok:
            record_failure(db, email, ip)
            flash("E-mail ou senha incorretos.", "error")
        else:
            db.execute("DELETE FROM login_attempts WHERE email = ?", (email,))
            db.commit()
            start_session(user["id"], user["password_hash"])
            return redirect(safe_next(url_for("main.dashboard")))
    return render_template("auth/login.html")


@bp.route("/sair", methods=("POST",))
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/perfil", methods=("GET", "POST"))
@login_required
def profile():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:120]
        business = request.form.get("business_name", "").strip()[:120]
        new_password = request.form.get("new_password", "")
        current = request.form.get("current_password", "")[:MAX_PASSWORD]
        row = db.execute("SELECT password_hash FROM users WHERE id = ?", (g.user["id"],)).fetchone()
        if not name:
            flash("Informe seu nome.", "error")
        elif new_password and not check_password_hash(row["password_hash"], current):
            flash("A senha atual está incorreta.", "error")
        elif new_password and validate_password(new_password, g.user["email"]):
            flash(validate_password(new_password, g.user["email"]), "error")
        else:
            db.execute("UPDATE users SET name = ?, business_name = ? WHERE id = ?", (name, business or None, g.user["id"]))
            if new_password:
                new_hash = generate_password_hash(new_password)
                db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, g.user["id"]))
                session["pwv"] = password_fingerprint(new_hash)  # esta sessão continua; as outras são desconectadas
            db.commit()
            flash("Dados atualizados." + (" Os outros aparelhos conectados foram desconectados." if new_password else ""), "success")
            return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html")
