"""Testes do sistema. Rodam no SQLite sempre e também no PostgreSQL quando
TEST_DATABASE_URL estiver definido (ex.: um Postgres local ou um projeto Supabase de teste).
ATENÇÃO: o banco de TEST_DATABASE_URL é apagado a cada teste."""
import os
import secrets
import tempfile

import pytest

from doceria import create_app, services
from doceria.db import get_db
from doceria.utils import Period, parse_number, qty, to_base

PG_URL = os.environ.get("TEST_DATABASE_URL")
PASSWORD = secrets.token_urlsafe(12)  # senhas só de teste, geradas a cada execução
WRONG_PASSWORD = secrets.token_urlsafe(12)
BACKENDS = ["sqlite"] + (["postgres", "postgres-sem-pool"] if PG_URL else [])  # sem pool = modo Vercel


def _reset_postgres():
    import psycopg

    with psycopg.connect(PG_URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")


@pytest.fixture(params=BACKENDS)
def app(request):
    if request.param.startswith("postgres"):
        _reset_postgres()
        app = create_app({"TESTING": True, "DATABASE_URL": PG_URL, "SECRET_KEY": "test",
                          "DB_POOL": request.param == "postgres", "ALLOW_REGISTRATION": True})
        yield app
        if "doceria_pool" in app.extensions:
            app.extensions["doceria_pool"].close()
    else:
        fd, path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        app = create_app({"TESTING": True, "DATABASE": path, "DATABASE_URL": None, "SECRET_KEY": "test",
                          "ALLOW_REGISTRATION": True})
        yield app
        os.unlink(path)


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client):
    with client.session_transaction() as s:
        s.setdefault("_csrf", "tok")
        return s["_csrf"]


def post(client, url, data=None, **kw):
    data = dict(data or {})
    data["_csrf"] = csrf(client)
    return client.post(url, data=data, **kw)


def register(client, email="maria@ex.com"):
    return post(client, "/cadastro", {"name": "Maria", "email": email, "business_name": "Doces da Maria",
                                      "password": PASSWORD, "confirm": PASSWORD})


def user_id(app, email="maria@ex.com"):
    with app.app_context():
        return get_db().execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]


def ids_by_name(app, table):
    with app.app_context():
        return {r["name"]: r["id"] for r in get_db().execute(f"SELECT id, name FROM {table}").fetchall()}


# --------------------------------------------------------------------------- #
def test_parse_number_brazilian_formats():
    assert parse_number("1.234,56") == 1234.56
    assert parse_number("7,5") == 7.5
    assert parse_number("R$ 10") == 10
    assert parse_number("1.500") == 1500
    assert parse_number("2.5") == 2.5
    assert parse_number("") is None
    with pytest.raises(ValueError):
        parse_number("-3")


def test_units_and_period():
    assert to_base(1.5, "kg", "g") == 1500
    assert to_base(2, "dz", "un") == 24
    with pytest.raises(ValueError):
        to_base(1, "kg", "ml")
    assert qty(1500, "g") == "1,5 kg"
    assert qty(250, "ml") == "250 ml"
    p = Period(2026, 12)
    assert (p.start, p.end) == ("2026-12-01", "2026-12-31")
    assert p.next_args() == {"mes": "2027-01"} and p.prev_args() == {"mes": "2026-11"}
    assert Period(2026).start == "2026-01-01"


def test_requires_login_and_csrf(client):
    r = client.get("/painel")
    assert r.status_code == 302 and "/entrar" in r.headers["Location"]
    assert client.post("/cadastro", data={"name": "x"}).status_code == 400


def test_registration_closes_after_first_account(app, client):
    app.config["ALLOW_REGISTRATION"] = False  # comportamento real: aberto só até existir uma conta
    assert "Criar conta" in client.get("/entrar").get_data(as_text=True)
    assert client.get("/cadastro").status_code == 200
    assert register(client).status_code == 302          # a primeira conta é criada
    post(client, "/sair")
    assert "Criar conta" not in client.get("/entrar").get_data(as_text=True)
    r = client.get("/cadastro")                          # agora fechado
    assert r.status_code == 302 and "/entrar" in r.headers["Location"]
    r = register(client, "intrusa@ex.com")               # e um POST direto também é recusado
    assert r.status_code == 302 and "/entrar" in r.headers["Location"]
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    app.config["ALLOW_REGISTRATION"] = True              # a variável reabre o cadastro
    assert "Criar conta" in client.get("/entrar").get_data(as_text=True)


def test_register_login_logout(client):
    assert register(client).status_code == 302
    assert client.get("/painel").status_code == 200
    post(client, "/sair")
    assert client.get("/painel").status_code == 302
    r = post(client, "/entrar", {"email": "maria@ex.com", "password": WRONG_PASSWORD})
    assert "incorretos" in r.get_data(as_text=True)
    assert post(client, "/entrar", {"email": "maria@ex.com", "password": PASSWORD}).status_code == 302


def test_full_flow_cost_sale_profit_and_reports(app, client):
    register(client)
    post(client, "/estoque/novo", {"name": "Leite condensado", "unit": "g", "ref_price": "7,50", "ref_qty": "395",
                                   "ref_unit": "g", "min_stock": "1", "min_unit": "kg"})
    post(client, "/estoque/novo", {"name": "Chocolate em pó", "unit": "g"})
    post(client, "/estoque/novo", {"name": "Forminha", "unit": "un"})
    uid, ids = user_id(app), ids_by_name(app, "ingredients")
    with app.app_context():
        lc = services.get_ingredient(get_db(), uid, ids["Leite condensado"])
        assert lc["avg_cost"] == pytest.approx(7.5 / 395)
        assert lc["min_stock"] == 1000

    # compras
    post(client, "/compras/nova", {"ingredient_id": ids["Chocolate em pó"], "packs": "2", "quantity": "200",
                                   "unit": "g", "total_price": "30", "date": "2026-11-02"})
    post(client, "/compras/nova", {"ingredient_id": ids["Forminha"], "quantity": "100", "unit": "un",
                                   "total_price": "6,00", "date": "2026-11-02"})
    post(client, "/compras/nova", {"ingredient_id": ids["Leite condensado"], "quantity": "1,58", "unit": "kg",
                                   "total_price": "32", "date": "2026-11-03"})
    with app.app_context():
        db = get_db()
        choc = services.get_ingredient(db, uid, ids["Chocolate em pó"])
        assert choc["stock"] == 400 and choc["avg_cost"] == pytest.approx(30 / 400)
        lc = services.get_ingredient(db, uid, ids["Leite condensado"])
        assert lc["stock"] == pytest.approx(1580)
        assert lc["avg_cost"] == pytest.approx(32 / 1580)

    # receita de brigadeiro (rende 25)
    r = post(client, "/receitas/nova", {
        "name": "Brigadeiro", "yield_qty": "25", "yield_unit": "unidades", "other_costs": "1,00", "target_margin": "100",
        "ingredient_id": [ids["Leite condensado"], ids["Chocolate em pó"], ids["Forminha"]],
        "item_qty": ["395", "40", "2,5"], "item_unit": ["g", "g", "dz"],
    })
    assert r.status_code == 302
    rid = ids_by_name(app, "recipes")["Brigadeiro"]
    expected_material = 395 * 32 / 1580 + 40 * 30 / 400 + 30 * 0.06
    with app.app_context():
        calc = services.recipe_cost(get_db(), uid, rid)
        assert calc["material_cost"] == pytest.approx(expected_material)
        assert calc["suggested_price"] == pytest.approx((expected_material + 1) * 2)

    data = client.get(f"/receitas/{rid}/custo.json?receitas=2").get_json()
    assert data["material_cost"] == pytest.approx(round(expected_material * 2, 2))

    # venda em unidades: 50 brigadeiros = 2 receitas, por R$ 80
    r = post(client, "/vendas/nova", {"recipe_id": rid, "quantity": "50", "mode": "u", "price_charged": "80",
                                      "date": "2026-11-10", "customer": "Ana", "deduct_stock": "1"})
    assert r.status_code == 302
    # venda em receitas inteiras, com prejuízo
    post(client, "/vendas/nova", {"recipe_id": rid, "quantity": "1", "mode": "r", "price_charged": "5",
                                  "date": "2026-11-11", "deduct_stock": "1"})
    with app.app_context():
        db = get_db()
        assert services.get_ingredient(db, uid, ids["Leite condensado"])["stock"] == pytest.approx(1580 - 3 * 395)
        sales = db.execute("SELECT * FROM sales ORDER BY id").fetchall()
        assert sales[0]["batches"] == pytest.approx(2)
        assert services.sale_profit(sales[0]) == pytest.approx(80 - 2 * expected_material - 2)
        assert services.sale_profit(sales[1]) < 0
        assert services.sale_qty_label(services.get_sale(db, uid, sales[0]["id"])) == "50 unidades"

        s = services.period_summary(db, uid, "2026-11-01", "2026-11-30")
        assert s["sales_count"] == 2 and s["revenue"] == 85 and s["loss_count"] == 1
        assert s["purchases"] == pytest.approx(68)
        assert s["cash_balance"] == pytest.approx(85 - 68)

        cons = {m["name"]: m for m in services.material_consumption(db, uid, "2026-11-01", "2026-11-30")}
        assert cons["Leite condensado"]["quantity"] == pytest.approx(3 * 395)
        assert cons["Forminha"]["quantity"] == pytest.approx(90)
        assert cons["Chocolate em pó"]["bought_qty"] == 400
        assert services.material_consumption(db, uid, "2026-10-01", "2026-10-31") == []

    # mudar a receita depois não altera o histórico de consumo
    post(client, f"/receitas/{rid}/editar", {"name": "Brigadeiro", "yield_qty": "25", "yield_unit": "unidades",
                                            "other_costs": "1", "target_margin": "100",
                                            "ingredient_id": [ids["Leite condensado"]], "item_qty": ["1"], "item_unit": ["kg"]})
    with app.app_context():
        db = get_db()
        cons = {m["name"]: m for m in services.material_consumption(db, uid, "2026-11-01", "2026-11-30")}
        assert cons["Leite condensado"]["quantity"] == pytest.approx(3 * 395)
        plan = services.plan_production(db, uid, [(rid, 3)])
        assert plan["materials"][0]["needed"] == 3000

    # todas as páginas abrem
    sale_id = 1
    for url in ["/painel", "/estoque/", f"/estoque/{ids['Forminha']}/editar", "/estoque/novo", "/compras/?mes=2026-11",
                "/compras/nova", "/receitas/", f"/receitas/{rid}", f"/receitas/{rid}/editar", "/receitas/nova",
                f"/receitas/calcular?receita={rid}&qtd=100&modo=u&margem=150", "/receitas/calcular",
                "/vendas/?mes=2026-11", "/vendas/?ano=2026", "/vendas/?prejuizo=1&mes=2026-11", "/vendas/nova",
                f"/vendas/{sale_id}", "/financeiro/?mes=2026-11", "/financeiro/?mes=2026-11&tudo=1", "/financeiro/lancar",
                f"/relatorios/planejar?receita={rid}&qtd=3", f"/relatorios/planejar?receita={rid}&qtd=75&modo=u",
                "/relatorios/consumo.csv?mes=2026-11", "/relatorios/vendas.csv?ano=2026", "/relatorios/caixa.csv?mes=2026-11",
                "/perfil"]:
        resp = client.get(url)
        assert resp.status_code == 200, url
    assert client.get("/relatorios/?mes=2026-11").status_code == 302

    page = client.get("/financeiro/?mes=2026-11").get_data(as_text=True)
    assert "Resultado do período" in page and "Leite condensado" in page
    price = client.get(f"/receitas/calcular?receita={rid}&qtd=50&modo=u&margem=100").get_data(as_text=True)
    assert "Preço da encomenda" in price

    # excluir venda devolve o estoque
    post(client, "/vendas/1/excluir")
    with app.app_context():
        assert services.get_ingredient(get_db(), uid, ids["Leite condensado"])["stock"] == pytest.approx(1580 - 395)


def test_cash_entries_and_duplicate_names(app, client):
    register(client)
    post(client, "/financeiro/lancar", {"kind": "saida", "description": "Gás", "amount": "120", "category": "Gás", "date": "2026-11-05"})
    post(client, "/financeiro/lancar", {"kind": "entrada", "description": "Sinal", "amount": "50", "category": "Sinal de encomenda", "date": "2026-11-06"})
    with app.app_context():
        s = services.period_summary(get_db(), user_id(app), "2026-11-01", "2026-11-30")
        assert s["cash_balance"] == -70 and s["net_result"] == -70
    assert "Gás" in client.get("/financeiro/?mes=2026-11").get_data(as_text=True)

    post(client, "/estoque/novo", {"name": "Farinha", "unit": "g"})
    r = post(client, "/estoque/novo", {"name": "Farinha", "unit": "g"}, follow_redirects=True)
    assert "Já existe um item" in r.get_data(as_text=True)
    # depois do erro de nome repetido, o banco continua funcionando (rollback no Postgres)
    assert client.get("/estoque/").status_code == 200


def test_users_cannot_see_each_others_data(app, client):
    register(client, "a@ex.com")
    post(client, "/estoque/novo", {"name": "Farinha", "unit": "g"})
    farinha = ids_by_name(app, "ingredients")["Farinha"]
    post(client, "/sair")
    register(client, "b@ex.com")
    assert "Farinha" not in client.get("/estoque/").get_data(as_text=True)
    assert client.get(f"/estoque/{farinha}/editar").status_code == 404
    post(client, f"/estoque/{farinha}/excluir")
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM ingredients").fetchone()[0] == 1


def test_cannot_delete_ingredient_used_in_recipe(app, client):
    register(client)
    post(client, "/estoque/novo", {"name": "Ovo", "unit": "un"})
    ovo = ids_by_name(app, "ingredients")["Ovo"]
    post(client, "/receitas/nova", {"name": "Omelete doce", "yield_qty": "1", "ingredient_id": [str(ovo)],
                                    "item_qty": ["2"], "item_unit": ["un"]})
    r = post(client, f"/estoque/{ovo}/excluir", follow_redirects=True)
    assert "usado em 1 receita" in r.get_data(as_text=True)


def test_seed_demo(app):
    result = app.test_cli_runner().invoke(args=["seed-demo"])
    assert "demo@doceria.local" in result.output, result.output
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 5


# --------------------------------------------------------------------------- #
# Segurança
# --------------------------------------------------------------------------- #
def login(client, email="maria@ex.com", password=None):
    return post(client, "/entrar", {"email": email, "password": password or PASSWORD})


def test_security_headers_and_csp_nonce(app, client):
    r = client.get("/entrar")
    h = r.headers
    assert h["X-Frame-Options"] == "DENY" and h["X-Content-Type-Options"] == "nosniff"
    assert h["Referrer-Policy"] == "same-origin" and "noindex" in h["X-Robots-Tag"]
    assert h["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in h                      # só com HTTPS ligado
    csp = h["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "form-action 'self'" in csp and "'unsafe-inline'" not in csp
    nonce1 = csp.split("'nonce-")[1].split("'")[0]
    assert csp != client.get("/entrar").headers["Content-Security-Policy"]  # o nonce muda a cada acesso
    app.config["SESSION_COOKIE_SECURE"] = True
    assert "max-age=" in client.get("/entrar").headers["Strict-Transport-Security"]
    app.config["SESSION_COOKIE_SECURE"] = False
    assert client.get("/robots.txt").get_data(as_text=True).startswith("User-agent: *\nDisallow: /")

    # scripts embutidos nas telas levam o nonce do próprio acesso
    register(client)
    page = client.get("/compras/nova")
    assert f'nonce="{page.headers["Content-Security-Policy"].split("nonce-")[1].split(chr(39))[0]}"' in page.get_data(as_text=True)
    assert nonce1 not in page.get_data(as_text=True)


def test_session_cookie_is_host_prefixed_and_secure():
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    try:
        a = create_app({"TESTING": True, "DATABASE": path, "DATABASE_URL": None, "SECRET_KEY": "test", "SESSION_COOKIE_SECURE": True})
        cookie = a.test_client().get("/entrar").headers["Set-Cookie"]
        assert cookie.startswith("__Host-session=") and "Secure" in cookie and "HttpOnly" in cookie
        assert "SameSite=Lax" in cookie and "Path=/" in cookie and "Domain" not in cookie
    finally:
        os.unlink(path)


def test_login_lockout_after_repeated_failures(app, client):
    register(client)
    post(client, "/sair")
    for _ in range(5):
        assert "incorretos" in login(client, password=WRONG_PASSWORD).get_data(as_text=True)
    r = login(client)  # mesmo com a senha certa, fica bloqueado
    assert r.status_code == 429 and "Muitas tentativas" in r.get_data(as_text=True)
    assert client.get("/painel").status_code == 302
    with app.app_context():                                  # passam os 15 minutos
        db = get_db()
        db.execute("UPDATE login_attempts SET at = at - 1000")
        db.commit()
    assert login(client).status_code == 302
    with app.app_context():                                  # entrar com sucesso zera a contagem
        assert get_db().execute("SELECT COUNT(*) FROM login_attempts").fetchone()[0] == 0


def test_unknown_email_is_throttled_too(app, client):
    register(client)
    post(client, "/sair")
    for _ in range(5):
        login(client, email="nao-existe@ex.com", password=WRONG_PASSWORD)
    assert login(client, email="nao-existe@ex.com").status_code == 429
    assert login(client).status_code == 302                  # a conta verdadeira não é afetada


def test_password_policy_on_register(app, client):
    for weak in ["abc123", "12345678", "aaaaaaaaaa", "password1", "maria@ex.com"]:
        r = post(client, "/cadastro", {"name": "Maria", "email": "maria@ex.com", "password": weak, "confirm": weak})
        assert r.status_code == 200, weak
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    assert register(client).status_code == 302


def test_change_password_needs_current_and_logs_out_other_devices(app, client):
    register(client)
    other = app.test_client()
    assert login(other).status_code == 302 and other.get("/painel").status_code == 200
    new = secrets.token_urlsafe(12)

    r = post(client, "/perfil", {"name": "Maria", "new_password": new, "current_password": WRONG_PASSWORD})
    assert "senha atual está incorreta" in r.get_data(as_text=True)
    r = post(client, "/perfil", {"name": "Maria", "new_password": "123", "current_password": PASSWORD})
    assert "pelo menos 8" in r.get_data(as_text=True)
    assert other.get("/painel").status_code == 200           # nada mudou até agora

    assert post(client, "/perfil", {"name": "Maria", "new_password": new, "current_password": PASSWORD}).status_code == 302
    assert client.get("/painel").status_code == 200          # este aparelho continua conectado
    assert other.get("/painel").status_code == 302           # o outro foi desconectado
    post(client, "/sair")
    assert "incorretos" in login(client).get_data(as_text=True)   # a senha antiga não vale mais
    assert login(client, password=new).status_code == 302


def test_login_next_cannot_leave_the_site(client):
    register(client)
    post(client, "/sair")
    for bad in ["//evil.com", "/\\evil.com", "https://evil.com", "javascript:alert(1)", "/\t/evil.com", "evil.com"]:
        r = post(client, "/entrar?next=" + bad, {"email": "maria@ex.com", "password": PASSWORD})
        assert r.status_code == 302 and r.headers["Location"].endswith("/painel"), bad
        post(client, "/sair")
    r = post(client, "/entrar?next=/vendas/", {"email": "maria@ex.com", "password": PASSWORD})
    assert r.headers["Location"].endswith("/vendas/")


def test_limits_on_numbers_and_request_size(client):
    with pytest.raises(ValueError):
        parse_number("99999999999999")
    register(client)
    r = client.post("/cadastro", data={"_csrf": csrf(client), "x": "a" * 2_000_000})
    assert r.status_code == 413


def test_secret_key_is_required_with_a_real_database():
    from doceria import DEV_SECRET

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app({"TESTING": False, "SECRET_KEY": DEV_SECRET, "DATABASE_URL": "postgresql://x@127.0.0.1/x"})


@pytest.mark.skipif(not PG_URL, reason="precisa de PostgreSQL")
def test_postgres_blocks_supabase_public_roles(app):
    import psycopg

    if not app.config.get("DATABASE_URL"):
        pytest.skip("este teste é só para as variantes com PostgreSQL")

    with psycopg.connect(PG_URL, autocommit=True) as conn:
        try:
            for role in ("anon", "authenticated"):
                conn.execute(f"DO $$ BEGIN CREATE ROLE {role} NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        except psycopg.Error:
            pytest.skip("sem permissão para criar os papéis do Supabase")
        conn.execute("GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA public TO anon, authenticated")
        with app.app_context():                               # roda o esquema de novo: deve tirar as permissões
            from doceria.db import init_db

            init_db()
        for role in ("anon", "authenticated"):
            assert conn.execute("SELECT has_table_privilege(%s, 'public.users', 'SELECT')", (role,)).fetchone()[0] is False
            assert conn.execute("SELECT has_table_privilege(%s, 'public.sales', 'INSERT')", (role,)).fetchone()[0] is False
        rls = conn.execute("SELECT bool_and(relrowsecurity) FROM pg_class WHERE relname IN "
                           "('users','ingredients','purchases','recipes','recipe_items','sales','sale_items','cash_entries','login_attempts')").fetchone()[0]
        assert rls is True
