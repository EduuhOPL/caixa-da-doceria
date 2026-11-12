(function () {
  "use strict";

  var FACTORS = { g: 1, kg: 1000, ml: 1, L: 1000, un: 1, dz: 12 };
  var UNITS_FOR = window.UNITS_FOR || { g: ["g", "kg"], ml: ["ml", "L"], un: ["un", "dz"] };

  function parseNum(v) {
    if (v === null || v === undefined) return NaN;
    var t = String(v).replace(/R\$|\s/g, "");
    if (t === "") return NaN;
    if (t.indexOf(",") >= 0) t = t.replace(/\./g, "").replace(",", ".");
    else if (/^-?\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, "");
    return parseFloat(t);
  }

  function brl(v) {
    return (v || 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  function isoDate(d) {
    var z = function (n) { return (n < 10 ? "0" : "") + n; };
    return d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate());
  }

  function fillUnits(select, base, selected) {
    if (!select) return;
    var units = UNITS_FOR[base] || [];
    var current = selected || select.dataset.selected || select.value;
    select.innerHTML = "";
    units.forEach(function (u) {
      var o = document.createElement("option");
      o.value = u;
      o.textContent = u;
      if (u === current) o.selected = true;
      select.appendChild(o);
    });
  }

  // Datas vazias = hoje
  document.querySelectorAll("input[data-today]").forEach(function (el) {
    if (!el.value) el.value = isoDate(new Date());
  });

  // Atalhos de período
  document.querySelectorAll("[data-period-shortcuts]").forEach(function (box) {
    var form = box.closest("form");
    var now = new Date();
    var options = [
      ["Este mês", new Date(now.getFullYear(), now.getMonth(), 1), new Date(now.getFullYear(), now.getMonth() + 1, 0)],
      ["Mês passado", new Date(now.getFullYear(), now.getMonth() - 1, 1), new Date(now.getFullYear(), now.getMonth(), 0)],
      ["7 dias", new Date(now.getFullYear(), now.getMonth(), now.getDate() - 6), now],
      ["Este ano", new Date(now.getFullYear(), 0, 1), new Date(now.getFullYear(), 11, 31)],
    ];
    options.forEach(function (opt) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.textContent = opt[0];
      b.addEventListener("click", function () {
        form.querySelector("[name=inicio]").value = isoDate(opt[1]);
        form.querySelector("[name=fim]").value = isoDate(opt[2]);
        form.submit();
      });
      box.appendChild(b);
    });
  });

  // Formulário de ingrediente: unidade base muda as opções
  document.querySelectorAll("[data-base-unit]").forEach(function (sel) {
    var form = sel.closest("form");
    var update = function () {
      form.querySelectorAll("[data-unit-choices]").forEach(function (s) { fillUnits(s, sel.value); });
    };
    sel.addEventListener("change", update);
    update();
  });

  // Selects de ingrediente que controlam a unidade da mesma linha/formulário
  function bindIngredientSelect(sel) {
    var scope = sel.closest(".item-row") || sel.closest("form");
    var unitSel = scope.querySelector("[data-unit-choices]");
    var update = function (keepSelected) {
      var opt = sel.options[sel.selectedIndex];
      var base = opt && opt.dataset.unit;
      if (base) fillUnits(unitSel, base, keepSelected ? undefined : base);
      else if (unitSel) unitSel.innerHTML = "";
      recalcRecipe();
    };
    sel.addEventListener("change", function () { update(false); });
    update(true);
  }

  // Formulário de receita: custo em tempo real
  function recalcRecipe() {
    var form = document.getElementById("recipe-form");
    if (!form) return;
    var total = 0;
    form.querySelectorAll(".item-row").forEach(function (row) {
      var sel = row.querySelector("[data-ingredient-select]");
      var opt = sel.options[sel.selectedIndex];
      var q = parseNum(row.querySelector("[name=item_qty]").value);
      var unit = row.querySelector("[name=item_unit]").value;
      var cell = row.querySelector(".item-cost");
      if (!opt || !opt.value || isNaN(q)) { cell.textContent = "—"; return; }
      var cost = q * (FACTORS[unit] || 1) * parseFloat(opt.dataset.cost || 0);
      total += cost;
      cell.textContent = brl(cost);
    });
    var other = parseNum(form.querySelector("[name=other_costs]").value) || 0;
    document.getElementById("recipe-total").textContent =
      "Ingredientes " + brl(total) + " · com outros custos " + brl(total + other);
  }

  document.querySelectorAll("[data-ingredient-select]").forEach(bindIngredientSelect);

  var recipeForm = document.getElementById("recipe-form");
  if (recipeForm) {
    recipeForm.addEventListener("input", recalcRecipe);
    recalcRecipe();
  }

  // Linhas dinâmicas (receita e planejamento)
  var addBtn = document.getElementById("add-row");
  if (addBtn) {
    addBtn.addEventListener("click", function () {
      var tbody = document.getElementById("items");
      var first = tbody.querySelector(".item-row");
      var row = first.cloneNode(true);
      row.querySelectorAll("input").forEach(function (i) { i.value = i.name === "qtd" ? "1" : ""; });
      row.querySelectorAll("select").forEach(function (s) { s.selectedIndex = 0; s.dataset.selected = ""; });
      var unitSel = row.querySelector("[data-unit-choices]");
      if (unitSel) unitSel.innerHTML = "";
      var cost = row.querySelector(".item-cost");
      if (cost) cost.textContent = "—";
      tbody.appendChild(row);
      var ing = row.querySelector("[data-ingredient-select]");
      if (ing) bindIngredientSelect(ing);
      var focus = row.querySelector("select");
      if (focus) focus.focus();
    });
  }
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-remove-row]");
    if (!btn) return;
    var tbody = btn.closest("tbody");
    var row = btn.closest(".item-row");
    if (tbody.querySelectorAll(".item-row").length > 1) row.remove();
    else {
      row.querySelectorAll("input").forEach(function (i) { i.value = ""; });
      row.querySelectorAll("select").forEach(function (s) { s.selectedIndex = 0; });
    }
    recalcRecipe();
  });

  // Formulário de venda: custo e lucro em tempo real
  var saleForm = document.getElementById("sale-form");
  if (saleForm) {
    var baseUrl = saleForm.dataset.costUrl;
    var last = null;
    var box = document.getElementById("profit-box");
    var $ = function (id) { return document.getElementById(id); };

    var showProfit = function () {
      if (!last) { box.hidden = true; return; }
      box.hidden = false;
      var otherInput = parseNum(saleForm.other_costs.value);
      var other = isNaN(otherInput) ? last.other_costs : otherInput;
      var total = last.material_cost + other;
      var price = parseNum(saleForm.price_charged.value);
      $("pb-material").textContent = brl(last.material_cost);
      $("pb-other").textContent = brl(other);
      $("pb-total").textContent = brl(total);
      $("pb-suggested").textContent = brl(last.suggested_price);
      $("yield-info").textContent = "= " + last.yield_total.toLocaleString("pt-BR") + " " + last.yield_unit;
      saleForm.other_costs.placeholder = String(last.other_costs.toFixed(2)).replace(".", ",") + " (da receita)";
      var res = box.querySelector(".pb-result");
      if (isNaN(price)) {
        $("pb-label").textContent = "Lucro";
        $("pb-profit").textContent = "informe o valor cobrado";
        res.className = "pb-result";
      } else {
        var p = price - total;
        $("pb-label").textContent = p >= 0 ? "Lucro" : "Prejuízo";
        $("pb-profit").textContent = brl(Math.abs(p)) + (price > 0 ? " (" + (p / price * 100).toFixed(1).replace(".", ",") + "%)" : "");
        res.className = "pb-result " + (p >= 0 ? "pos" : "neg");
      }
      var miss = $("pb-stock");
      if (last.missing_stock.length && saleForm.deduct_stock.checked) {
        miss.hidden = false;
        miss.textContent = "⚠️ Estoque insuficiente de: " + last.missing_stock.join(", ") + " (o estoque vai ficar negativo).";
      } else miss.hidden = true;
    };

    var fetchCost = function () {
      var id = saleForm.recipe_id.value;
      if (!id) { last = null; showProfit(); return; }
      var batches = saleForm.batches.value || "1";
      fetch(baseUrl.replace(/\/0\//, "/" + id + "/") + "?receitas=" + encodeURIComponent(batches), { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) { last = data; showProfit(); })
        .catch(function () { last = null; showProfit(); });
    };

    saleForm.recipe_id.addEventListener("change", fetchCost);
    saleForm.batches.addEventListener("input", fetchCost);
    saleForm.price_charged.addEventListener("input", showProfit);
    saleForm.other_costs.addEventListener("input", showProfit);
    saleForm.deduct_stock.addEventListener("change", showProfit);
    fetchCost();
  }

  // Caixa: categoria muda conforme entrada/saída
  var kinds = document.querySelectorAll("[data-kind]");
  if (kinds.length) {
    var catOut = document.querySelector("[data-cat-out]");
    var catIn = document.querySelector("[data-cat-in]");
    var sync = function () {
      var isIn = document.querySelector("[data-kind]:checked").value === "entrada";
      catIn.hidden = catIn.disabled = !isIn;
      catOut.hidden = catOut.disabled = isIn;
    };
    kinds.forEach(function (k) { k.addEventListener("change", sync); });
    sync();
  }
})();
