/* Live price and profit on the product page. Works with the "How to set the price" box in each price row. */
(function () {
  function val(row, suffix) { var i = row.querySelector('[name$="-' + suffix + '"]'); return i ? i : null; }
  function num(i) { return i ? parseFloat((i.value || "").replace(/,/g, "")) || 0 : 0; }
  function money(n) { return Math.round(n).toLocaleString(); }

  function update(row) {
    var mode = val(row, "pricing"), cost = val(row, "cost"), pv = val(row, "profit_value"), price = val(row, "price");
    if (!mode || !price) return;
    var m = mode.value || "type", c = num(cost);
    var pvBox = pv && (pv.closest(".field-profit_value") || pv.parentElement);
    if (pvBox) pvBox.style.opacity = m === "type" ? ".35" : "1";
    if (pv) pv.disabled = m === "type";
    price.readOnly = m !== "type";
    price.style.opacity = m === "type" ? "1" : ".7";
    if (m === "amount") price.value = Math.round(c + num(pv));
    if (m === "percent") price.value = Math.round(c * (1 + num(pv) / 100));
    var out = row.querySelector(".field-profit_now");
    if (out && c && num(price)) {
      var p = num(price) - c, pct = Math.round(1000 * p / num(price)) / 10;
      var node = out.querySelector(".gx-live") || out.appendChild(document.createElement("div"));
      node.className = "gx-live";
      node.style.cssText = "font-weight:600;color:" + (p < 0 ? "#d70015" : "#248a3d");
      node.textContent = (p < 0 ? "Loss " : "Profit ") + money(Math.abs(p)) + " per pair (" + pct + "% of the price)";
      // hide the saved text when live text exists
      Array.prototype.forEach.call(out.childNodes, function (n) { if (n !== node && n.nodeType === 3) n.textContent = ""; });
    }
  }
  function rowOf(el) { return el.closest("tr, .inline-related, .form-row, [id^='prices-']"); }
  function all() { document.querySelectorAll('[name$="-pricing"]').forEach(function (s) { var r = rowOf(s); if (r) update(r); }); }
  document.addEventListener("input", function (e) { var r = e.target.name && /-(cost|pricing|profit_value|price)$/.test(e.target.name) ? rowOf(e.target) : null; if (r) update(r); });
  document.addEventListener("change", function (e) { var r = e.target.name && /-(cost|pricing|profit_value|price)$/.test(e.target.name) ? rowOf(e.target) : null; if (r) update(r); });
  document.addEventListener("DOMContentLoaded", all);
  var obs = new MutationObserver(function () { obs.disconnect(); all(); obs.observe(document.body, { childList: true, subtree: true }); });
  document.addEventListener("DOMContentLoaded", function () { obs.observe(document.body, { childList: true, subtree: true }); });
})();
