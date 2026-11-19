from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .utils import login_required, safe_next

bp = Blueprint("auth", __name__)


def registration_open():
    """Cadastro aberto só enquanto não existe nenhuma conta (a primeira pessoa a entrar cria a dela).
    Depois fecha sozinho. Para reabrir: variável ALLOW_REGISTRATION=1."""
    if current_app.config.get("ALLOW_REGISTRATION"):
        return True
    return get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


@bp.app_context_processor
def inject_registration():
    return {"registration_open": registration_open}


@bp.route("/cadastro", methods=("GET", "POST"))
def register():
    if g.user:
        return redirect(url_for("main.dashboard"))
    if not registration_open():
        flash("O cadastro está fechado. Entre com a sua conta.", "info")
        return redirect(url_for("auth.login"))
    form = request.form
    if request.method == "POST":
        name = form.get("name", "").strip()
        email = form.get("email", "").strip().lower()
        business = form.get("business_name", "").strip()
        password = form.get("password", "")
        error = None
        if not name:
            error = "Informe seu nome."
        elif "@" not in email:
            error = "Informe um e-mail válido."
        elif len(password) < 6:
            error = "A senha precisa ter pelo menos 6 caracteres."
        elif password != form.get("confirm", ""):
            error = "As senhas não conferem."
        if error is None:
            db = get_db()
            if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                error = "Já existe uma conta com esse e-mail."
            else:
                cur = db.execute(
                    "INSERT INTO users (name, email, business_name, password_hash) VALUES (?, ?, ?, ?)",
                    (name, email, business or None, generate_password_hash(password)),
                )
                db.commit()
                session.clear()
                session["user_id"] = cur.lastrowid
                flash("Conta criada. Comece cadastrando os itens do seu estoque.", "success")
                return redirect(url_for("ingredientes.index"))
        flash(error, "error")
    return render_template("auth/register.html", form=form)


@bp.route("/entrar", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("E-mail ou senha incorretos.", "error")
        else:
            session.clear()
            session["user_id"] = user["id"]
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
        name = request.form.get("name", "").strip()
        business = request.form.get("business_name", "").strip()
        new_password = request.form.get("new_password", "")
        if not name:
            flash("Informe seu nome.", "error")
        elif new_password and len(new_password) < 6:
            flash("A nova senha precisa ter pelo menos 6 caracteres.", "error")
        else:
            db.execute("UPDATE users SET name = ?, business_name = ? WHERE id = ?",
                       (name, business or None, g.user["id"]))
            if new_password:
                db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                           (generate_password_hash(new_password), g.user["id"]))
            db.commit()
            flash("Dados atualizados.", "success")
            return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html")
