(function () {
  "use strict";

  var FACTORS = { g: 1, kg: 1000, ml: 1, L: 1000, un: 1, dz: 12 };
  var UNITS_FOR = window.UNITS_FOR || { g: ["g", "kg"], ml: ["ml", "L"], un: ["un", "dz"] };
  var LABEL = window.UNIT_LABEL || { g: "g", kg: "kg", ml: "ml", L: "litros", un: "unid.", dz: "dúzias" };
  var BRL = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
  function brl(v) { return BRL.format(v || 0); }
  function num(v, d) { return (v || 0).toLocaleString("pt-BR", { maximumFractionDigits: d === undefined ? 2 : d }); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function parseNum(v) {
    if (v === null || v === undefined) return NaN;
    var t = String(v).replace(/R\$|\s/g, "");
    if (t === "") return NaN;
    if (t.indexOf(",") >= 0) t = t.replace(/\./g, "").replace(",", ".");
    else if (/^-?\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, "");
    var n = Number(t);
    return isFinite(n) ? n : NaN;
  }
  function iso(d) { var z = function (n) { return (n < 10 ? "0" : "") + n; }; return d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate()); }
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function fillUnits(sel, base, preferred) {
    if (!sel) return;
    var cur = preferred || sel.dataset.selected || sel.value;
    sel.innerHTML = (UNITS_FOR[base] || []).map(function (u) { return '<option value="' + u + '"' + (u === cur ? " selected" : "") + ">" + LABEL[u] + "</option>"; }).join("");
  }
  function calcBox(rows, total, note) {
    return '<div class="calc"><table><tbody>' + rows.map(function (r) { return "<tr><td>" + r[0] + "</td><td>" + r[1] + "</td></tr>"; }).join("") +
      (total ? '<tr class="total"><td>' + total[0] + "</td><td>" + total[1] + "</td></tr>" : "") + "</tbody></table>" + (note ? '<div class="note">' + note + "</div>" : "") + "</div>";
  }

  // Datas vazias = hoje
  $$("input[data-today]").forEach(function (el) { if (!el.value) el.value = iso(new Date()); });

  // Linhas de tabela clicáveis
  document.addEventListener("click", function (e) {
    var tr = e.target.closest("tr[data-href]");
    if (!tr || e.target.closest("a, button, form, input, select")) return;
    window.location.href = tr.dataset.href;
  });
  document.addEventListener("keydown", function (e) {
    var tr = e.target.closest && e.target.closest("tr[data-href]");
    if (tr && e.target === tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); window.location.href = tr.dataset.href; }
  });

  // Confirmação antes de excluir
  document.addEventListener("submit", function (e) {
    var msg = e.target.dataset && e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Formulários GET que se atualizam sozinhos (busca, calcular preço, quantidade de receitas)
  $$("form.auto-submit").forEach(function (form) {
    var timer;
    form.addEventListener("change", function (e) {
      if (e.target.dataset.reset) { var r = form.querySelector('[name="' + e.target.dataset.reset + '"]'); if (r) r.value = ""; }
      form.submit();
    });
    form.addEventListener("input", function (e) {
      if (!e.target.hasAttribute("data-debounce")) return;
      clearTimeout(timer);
      timer = setTimeout(function () { form.submit(); }, 450);
    });
  });
  var search = $("input[data-debounce]");
  if (search && search.value) { search.focus(); var l = search.value.length; try { search.setSelectionRange(l, l); } catch (x) { /* ok */ } }

  // Item novo: unidade de medida muda as opções de unidade
  $$("[data-base-unit]").forEach(function (r) {
    r.addEventListener("change", function () {
      var big = (window.BIG_UNIT || {})[r.value];
      $$("[data-unit-choices]").forEach(function (s) { fillUnits(s, r.value, big); });
    });
  });

  // Despesa/entrada: categoria muda conforme o tipo
  var kinds = $$("input[data-kind]");
  if (kinds.length) {
    var out = $("[data-cat-out]"), inn = $("[data-cat-in]");
    var sync = function () {
      var isIn = $("input[data-kind]:checked").value === "entrada";
      inn.hidden = inn.disabled = !isIn; out.hidden = out.disabled = isIn;
    };
    kinds.forEach(function (k) { k.addEventListener("change", sync); });
    sync();
  }

  // Registrar compra
  var buy = $("#buy-form");
  if (buy) {
    var bsel = $("#b-i"), bu = $("#b-u");
    var bsync = function () {
      var o = bsel.options[bsel.selectedIndex];
      var base = o && o.dataset.unit;
      if (base) fillUnits(bu, base, bu.dataset.selected || (base === "un" ? "un" : base === "g" ? "kg" : "L"));
      else bu.innerHTML = "";
      bu.dataset.selected = "";
      prev();
    };
    var prev = function () {
      var o = bsel.options[bsel.selectedIndex], el = $("#b-prev");
      var q = parseNum($("#b-q").value), v = parseNum($("#b-v").value);
      if (!o || !o.dataset.unit || !(q > 0) || isNaN(v)) { el.textContent = ""; return; }
      var base = o.dataset.unit, qb = q * (FACTORS[bu.value] || 1), per = function (c) { return base === "un" ? brl(c) + "/unid." : brl(c * 1000) + (base === "g" ? "/kg" : "/L"); };
      var avg = parseFloat(o.dataset.cost || 0);
      el.textContent = "Preço desta compra: " + per(v / qb) + (avg > 0 ? " · média anterior: " + per(avg) : "");
    };
    bsel.addEventListener("change", function () {
      if (bsel.value === "__new") { window.location.href = buy.dataset.newUrl; return; }
      bsync();
    });
    buy.addEventListener("input", prev);
    bsync();
  }

  // Receita: linhas de ingredientes com custo
  var rec = $("#recipe-form");
  var lines = $("#r-lines") || $("#p-lines");
  function bindLine(line) {
    var s = $(".p-name", line), u = $(".p-u", line);
    var o = s.options[s.selectedIndex];
    if (o && o.dataset.unit) fillUnits(u, o.dataset.unit);
    else if (o && o.dataset.yield) yieldOptions(u, o);
  }
  function yieldOptions(sel, o) {
    var cur = sel.dataset.selected || sel.value || "u";
    var html = '<option value="u"' + (cur === "u" ? " selected" : "") + ">" + esc(o.dataset.yieldUnit || "unidades") + "</option>";
    if (parseFloat(o.dataset.yield) !== 1) html += '<option value="r"' + (cur === "r" ? " selected" : "") + ">receitas inteiras</option>";
    sel.innerHTML = html;
  }
  function recalc() {
    if (!rec) return;
    var tot = 0;
    $$(".line", lines).forEach(function (l) {
      var s = $(".p-name", l), o = s.options[s.selectedIndex], q = parseNum($(".p-q", l).value), c = $(".cost", l);
      if (!o || !o.value || isNaN(q)) { c.textContent = ""; return; }
      var cost = parseFloat(o.dataset.cost || 0), v = q * (FACTORS[$(".p-u", l).value] || 1) * cost;
      tot += v;
      c.textContent = cost > 0 ? brl(v) : "Item sem preço informado";
    });
    var extra = parseNum($("#r-o").value) || 0, rend = parseNum($("#r-rend").value), m = parseNum($("#r-m").value) || 0, t = tot + extra;
    var rows = [["Ingredientes", brl(tot)]];
    if (extra) rows.push(["Custos extras", brl(extra)]);
    rows.push(["<b>Custo da receita</b>", "<b>" + brl(t) + "</b>"]);
    if (rend > 1) rows.push(["Custo por unidade", brl(t / rend)]);
    $("#r-sum").innerHTML = calcBox(rows, ["Preço sugerido (margem de " + num(m) + "%)", brl(t * (1 + m / 100))]);
  }
  if (lines) {
    $$(".line", lines).forEach(bindLine);
    lines.addEventListener("change", function (e) {
      if (e.target.classList.contains("p-name")) {
        var l = e.target.closest(".line"), u = $(".p-u", l), o = e.target.options[e.target.selectedIndex];
        u.dataset.selected = "";
        if (o && o.dataset.unit) fillUnits(u, o.dataset.unit, o.dataset.unit);
        else if (o && o.dataset.yield) yieldOptions(u, o);
        else u.innerHTML = "";
      }
      recalc();
    });
    lines.addEventListener("click", function (e) {
      var x = e.target.closest(".p-x"); if (!x) return;
      var all = $$(".line", lines);
      if (all.length > 1) x.closest(".line").remove();
      else { $$("input, select", all[0]).forEach(function (el) { if (el.tagName === "SELECT" && el.classList.contains("p-u")) el.innerHTML = ""; else el.value = ""; }); }
      recalc();
    });
    var add = $("#r-add");
    if (add) add.addEventListener("click", function () {
      var first = $(".line", lines), row = first.cloneNode(true);
      $$("input", row).forEach(function (i) { i.value = ""; });
      $(".p-name", row).selectedIndex = 0;
      $(".p-u", row).innerHTML = ""; $(".p-u", row).dataset.selected = "";
      var c = $(".cost", row); if (c) c.textContent = "";
      lines.appendChild(row);
      $(".p-name", row).focus();
    });
    if (rec) { rec.addEventListener("input", recalc); rec.addEventListener("change", recalc); recalc(); }
  }

  // Nova venda: custo e lucro enquanto digita
  var sale = $("#sale-form");
  if (sale) {
    var rs = $("#s-r"), us = $("#s-u"), ans = $("#s-ans"), hint = $("#s-qh"), last = null, req = 0;
    var opt = function () { return rs.options[rs.selectedIndex]; };
    var syncUnit = function () { var o = opt(); if (o && o.value) yieldOptions(us, o); else us.innerHTML = ""; us.dataset.selected = ""; };
    var batches = function () {
      var o = opt(), q = parseNum($("#s-q").value);
      if (!o || !o.value || !(q > 0)) return 0;
      return us.value === "r" ? q : q / (parseFloat(o.dataset.yield) || 1);
    };
    var show = function () {
      var o = opt(), b = batches();
      if (!o || !o.value) { hint.textContent = ""; ans.innerHTML = ""; return; }
      if (!b) { hint.textContent = "Uma receita rende " + num(parseFloat(o.dataset.yield)) + " " + o.dataset.yieldUnit + "."; ans.innerHTML = ""; return; }
      hint.textContent = us.value === "u" && parseFloat(o.dataset.yield) !== 1 ? "Equivale a " + num(b) + (b === 1 ? " receita." : " receitas.") : "";
      if (!last) return;
      var extraIn = parseNum($("#s-o").value), extra = isNaN(extraIn) ? last.other_costs : extraIn;
      var cost = last.material_cost + extra, v = parseNum($("#s-v").value);
      var rows = [["Ingredientes", brl(last.material_cost)]];
      if (extra) rows.push(["Custos extras", brl(extra)]);
      rows.push(["Custo total", brl(cost)]);
      var note = last.missing_stock.length && $("#s-b").checked ? '<span class="warn">Estoque insuficiente: ' + esc(last.missing_stock.join(", ")) + ".</span>" : "";
      if (isNaN(v)) { ans.innerHTML = calcBox(rows, ["Preço sugerido (margem de " + num(last.margin) + "%)", brl(cost * (1 + last.margin / 100))], note); return; }
      var pr = v - cost;
      rows.unshift(["Valor cobrado", brl(v)]);
      ans.innerHTML = calcBox(rows, [pr >= 0 ? "Lucro" : "Prejuízo", '<span class="' + (pr >= 0 ? "pos" : "neg") + '">' + brl(Math.abs(pr)) + (v > 0 ? " (" + num(pr / v * 100, 1) + "%)" : "") + "</span>"],
        (pr < 0 ? "Valor mínimo sem prejuízo: " + brl(cost) + ". " : "") + note);
    };
    var fetchCost = function () {
      var o = opt(), b = batches();
      if (!o || !o.value || !b) { last = null; show(); return; }
      var my = ++req;
      fetch(sale.dataset.costUrl.replace(/\/0\//, "/" + o.value + "/") + "?receitas=" + encodeURIComponent(String(b)), { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) { if (my === req) { last = d; show(); } })
        .catch(function () { if (my === req) { last = null; show(); } });
    };
    var t;
    rs.addEventListener("change", function () { syncUnit(); fetchCost(); });
    us.addEventListener("change", fetchCost);
    $("#s-q").addEventListener("input", function () { clearTimeout(t); t = setTimeout(fetchCost, 200); show(); });
    ["#s-v", "#s-o"].forEach(function (s) { $(s).addEventListener("input", show); });
    $("#s-b").addEventListener("change", show);
    if (rs.value) { var keep = us.dataset.selected; yieldOptions(us, opt()); if (keep) us.value = keep; fetchCost(); }
  }
})();
