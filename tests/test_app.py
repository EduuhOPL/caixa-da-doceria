import os
import tempfile

import pytest

from doceria import create_app, services
from doceria.db import get_db
from doceria.utils import parse_number, qty, to_base


@pytest.fixture
def app():
    fd, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(fd)
    app = create_app({"TESTING": True, "DATABASE": path, "SECRET_KEY": "test"})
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
    return post(client, "/cadastro", {
        "name": "Maria", "email": email, "business_name": "Doces da Maria",
        "password": "segredo1", "confirm": "segredo1",
    })


def user_id(app, email="maria@ex.com"):
    with app.app_context():
        return get_db().execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]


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


def test_units():
    assert to_base(1.5, "kg", "g") == 1500
    assert to_base(2, "dz", "un") == 24
    with pytest.raises(ValueError):
        to_base(1, "kg", "ml")
    assert qty(1500, "g") == "1,5 kg"
    assert qty(250, "ml") == "250 ml"


def test_requires_login(client):
    r = client.get("/painel")
    assert r.status_code == 302 and "/entrar" in r.headers["Location"]


def test_csrf_required(client):
    r = client.post("/cadastro", data={"name": "x"})
    assert r.status_code == 400


def test_register_login_logout(client):
    r = register(client)
    assert r.status_code == 302
    assert client.get("/painel").status_code == 200
    post(client, "/sair")
    assert client.get("/painel").status_code == 302
    r = post(client, "/entrar", {"email": "maria@ex.com", "password": "errada"})
    assert "incorretos" in r.get_data(as_text=True)
    r = post(client, "/entrar", {"email": "maria@ex.com", "password": "segredo1"})
    assert r.status_code == 302


def test_full_flow_cost_sale_profit_and_reports(app, client):
    register(client)
    # ingrediente com preço de referência: R$ 7,50 por 395 g
    post(client, "/ingredientes/novo", {"name": "Leite condensado", "unit": "g",
                                        "ref_price": "7,50", "ref_qty": "395", "ref_unit": "g",
                                        "min_stock": "1", "min_unit": "kg"})
    post(client, "/ingredientes/novo", {"name": "Chocolate em pó", "unit": "g"})
    post(client, "/ingredientes/novo", {"name": "Forminha", "unit": "un"})
    uid = user_id(app)
    with app.app_context():
        db = get_db()
        ids = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM ingredients")}
        lc = db.execute("SELECT * FROM ingredients WHERE id = ?", (ids["Leite condensado"],)).fetchone()
        assert lc["avg_cost"] == pytest.approx(7.5 / 395)
        assert lc["min_stock"] == 1000

    # compras: 2 x 200 g de chocolate por R$ 30; 1 cento de forminhas por R$ 6; 4 latas
    post(client, "/compras/", {"ingredient_id": ids["Chocolate em pó"], "packs": "2", "quantity": "200",
                               "unit": "g", "total_price": "30", "date": "2026-11-02"})
    post(client, "/compras/", {"ingredient_id": ids["Forminha"], "quantity": "100", "unit": "un",
                               "total_price": "6,00", "date": "2026-11-02"})
    post(client, "/compras/", {"ingredient_id": ids["Leite condensado"], "packs": "4", "quantity": "395",
                               "unit": "g", "total_price": "32", "date": "2026-11-03"})
    with app.app_context():
        db = get_db()
        choc = services.get_ingredient(db, uid, ids["Chocolate em pó"])
        assert choc["stock"] == 400 and choc["avg_cost"] == pytest.approx(30 / 400)
        lc = services.get_ingredient(db, uid, ids["Leite condensado"])
        assert lc["stock"] == 1580
        # custo médio ponderado: estoque anterior 0 -> preço da compra
        assert lc["avg_cost"] == pytest.approx(32 / 1580)

    # receita de brigadeiro (rende 25)
    r = post(client, "/receitas/nova", {
        "name": "Brigadeiro", "category": "Docinhos", "yield_qty": "25", "yield_unit": "unidades",
        "other_costs": "1,00", "target_margin": "100",
        "ingredient_id": [ids["Leite condensado"], ids["Chocolate em pó"], ids["Forminha"]],
        "item_qty": ["395", "40", "2,5"], "item_unit": ["g", "g", "dz"],
    })
    assert r.status_code == 302
    with app.app_context():
        db = get_db()
        rid = db.execute("SELECT id FROM recipes").fetchone()[0]
        calc = services.recipe_cost(db, uid, rid)
        expected_material = 395 * 32 / 1580 + 40 * 30 / 400 + 30 * 0.06
        assert calc["material_cost"] == pytest.approx(expected_material)
        assert calc["total_cost"] == pytest.approx(expected_material + 1)
        assert calc["suggested_price"] == pytest.approx((expected_material + 1) * 2)

    # API de custo usada no formulário de venda
    data = client.get(f"/receitas/{rid}/custo.json?receitas=2").get_json()
    assert data["material_cost"] == pytest.approx(round(expected_material * 2, 2))

    # venda com lucro: 2 receitas (50 brigadeiros) por R$ 80
    r = post(client, "/vendas/nova", {"recipe_id": rid, "batches": "2", "price_charged": "80",
                                      "date": "2026-11-10", "customer": "Ana", "deduct_stock": "1"})
    assert r.status_code == 302
    # venda com prejuízo: 1 receita por R$ 5
    post(client, "/vendas/nova", {"recipe_id": rid, "batches": "1", "price_charged": "5",
                                  "date": "2026-11-11", "deduct_stock": "1"})
    with app.app_context():
        db = get_db()
        lc = services.get_ingredient(db, uid, ids["Leite condensado"])
        assert lc["stock"] == pytest.approx(1580 - 3 * 395)
        sales = db.execute("SELECT * FROM sales ORDER BY id").fetchall()
        assert services.sale_profit(sales[0]) == pytest.approx(80 - 2 * expected_material - 2)
        assert services.sale_profit(sales[1]) < 0

        s = services.period_summary(db, uid, "2026-11-01", "2026-11-30")
        assert s["sales_count"] == 2
        assert s["revenue"] == 85
        assert s["loss_count"] == 1
        assert s["purchases"] == pytest.approx(68)
        assert s["cash_balance"] == pytest.approx(85 - 68)

        cons = {m["name"]: m for m in services.material_consumption(db, uid, "2026-11-01", "2026-11-30")}
        assert cons["Leite condensado"]["quantity"] == pytest.approx(3 * 395)
        assert cons["Forminha"]["quantity"] == pytest.approx(90)
        assert cons["Chocolate em pó"]["bought_qty"] == 400
        # fora do período não aparece nada
        assert services.material_consumption(db, uid, "2026-10-01", "2026-10-31") == []

    # mudar a receita depois NÃO altera o histórico de consumo
    post(client, f"/receitas/{rid}/editar", {
        "name": "Brigadeiro", "yield_qty": "25", "yield_unit": "unidades", "other_costs": "1",
        "target_margin": "100", "ingredient_id": [ids["Leite condensado"]], "item_qty": ["1"],
        "item_unit": ["kg"],
    })
    with app.app_context():
        db = get_db()
        cons = {m["name"]: m for m in services.material_consumption(db, uid, "2026-11-01", "2026-11-30")}
        assert cons["Leite condensado"]["quantity"] == pytest.approx(3 * 395)

    # planejamento: 3 receitas -> precisa 3 kg de leite condensado
    with app.app_context():
        db = get_db()
        plan = services.plan_production(db, uid, [(rid, 3)])
        row = plan["materials"][0]
        assert row["needed"] == 3000
        assert row["missing"] == pytest.approx(3000 - (1580 - 3 * 395))

    # todas as páginas renderizam
    for url in ["/painel", "/ingredientes/", f"/ingredientes/{ids['Forminha']}/editar", "/compras/",
                "/receitas/", f"/receitas/{rid}", f"/receitas/{rid}/editar", "/vendas/", "/vendas/nova",
                "/vendas/1", "/caixa/", "/relatorios/?inicio=2026-11-01&fim=2026-11-30",
                f"/relatorios/planejar?receita={rid}&qtd=3", "/relatorios/consumo.csv", "/relatorios/vendas.csv",
                "/perfil"]:
        resp = client.get(url)
        assert resp.status_code == 200, url

    # excluir venda devolve o estoque
    post(client, "/vendas/1/excluir")
    with app.app_context():
        lc = services.get_ingredient(get_db(), uid, ids["Leite condensado"])
        assert lc["stock"] == pytest.approx(1580 - 395)


def test_cash_manual_entries(app, client):
    register(client)
    post(client, "/caixa/", {"kind": "saida", "description": "Gás", "amount": "120",
                             "category": "Gás", "date": "2026-11-05"})
    post(client, "/caixa/", {"kind": "entrada", "description": "Sinal", "amount": "50",
                             "category": "Sinal de encomenda", "date": "2026-11-06"})
    with app.app_context():
        s = services.period_summary(get_db(), user_id(app), "2026-11-01", "2026-11-30")
        assert s["cash_balance"] == -70
    r = client.get("/caixa/?inicio=2026-11-01&fim=2026-11-30")
    assert "Gás" in r.get_data(as_text=True)


def test_users_cannot_see_each_others_data(app, client):
    register(client, "a@ex.com")
    post(client, "/ingredientes/novo", {"name": "Farinha", "unit": "g"})
    post(client, "/sair")
    register(client, "b@ex.com")
    assert "Farinha" not in client.get("/ingredientes/").get_data(as_text=True)
    assert client.get("/ingredientes/1/editar").status_code == 404
    post(client, "/ingredientes/1/excluir")
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM ingredients").fetchone()[0] == 1


def test_cannot_delete_ingredient_used_in_recipe(app, client):
    register(client)
    post(client, "/ingredientes/novo", {"name": "Ovo", "unit": "un"})
    post(client, "/receitas/nova", {"name": "Omelete doce", "yield_qty": "1", "ingredient_id": ["1"],
                                    "item_qty": ["2"], "item_unit": ["un"]})
    r = post(client, "/ingredientes/1/excluir", follow_redirects=True)
    assert "usado em 1 receita" in r.get_data(as_text=True)


def test_seed_demo(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["seed-demo"])
    assert "demo@doceria.local" in result.output
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 5
