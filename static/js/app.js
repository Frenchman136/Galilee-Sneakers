/* Sole & Stride storefront script. Vanilla JS + Motion. The site works without it (server-rendered pages);
   this adds the bag, filters, size picker and the soft animations. */
(function () {
  "use strict";
  let body = document.body;
  let CC = body.dataset.cc,
    CUR = body.dataset.currency;
  let $ = function (s, r) {
    return (r || document).querySelector(s);
  };
  let $$ = function (s, r) {
    return Array.prototype.slice.call((r || document).querySelectorAll(s));
  };
  let reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let M = window.Motion || {};
  let EASE = [0.28, 0.11, 0.32, 1];

  function money(n) {
    return CUR + "\u00a0" + Number(n).toLocaleString("en-US");
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      }[c];
    });
  }
  function csrf() {
    let m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.content : "";
  }
  function api(method, url, data) {
    return fetch(url + (url.indexOf("?") > -1 ? "&" : "?") + "country=" + CC, {
      method: method,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: data ? JSON.stringify(data) : undefined,
    }).then(function (r) {
      return r.json().then(function (j) {
        j._ok = r.ok;
        return j;
      });
    });
  }
  function anim(el, kf, opt) {
    if (!el) return;
    if (reduce || !M.animate) {
      Object.keys(kf).forEach(function (k) {
        let v = kf[k];
        if (k === "opacity")
          el.style.opacity = Array.isArray(v) ? v[v.length - 1] : v;
      });
      return;
    }
    return M.animate(
      el,
      kf,
      Object.assign({ duration: 0.5, ease: EASE }, opt || {}),
    );
  }
  function toast(msg) {
    let t = document.createElement("div");
    t.className = "toast";
    t.textContent = msg;
    $("#toast-root").appendChild(t);
    anim(
      t,
      {
        opacity: [0, 1],
        transform: ["translate(-50%,12px)", "translate(-50%,0)"],
      },
      { duration: 0.35 },
    );
    setTimeout(function () {
      let a = anim(t, { opacity: 0 }, { duration: 0.3 });
      setTimeout(function () {
        t.remove();
      }, 320);
    }, 2600);
  }

  /* ---------- images: fade in when loaded ---------- */
  function watchImages(root) {
    $$("img.img-fade:not([data-w])", root).forEach(function (img) {
      img.dataset.w = "1";
      let done = function () {
        img.classList.add("is-loaded");
        let p = img.closest(".shimmer");
        if (p) p.classList.remove("shimmer");
      };
      if (img.complete && img.naturalWidth) done();
      else {
        img.addEventListener("load", done);
        img.addEventListener("error", done);
      }
    });
  }
  watchImages();

  /* ---------- sheets & drawer ---------- */
  let overlay = $("#overlay"),
    openEl = null;
  function openSheet(id) {
    let el = document.getElementById(id);
    if (!el) return;
    closeAll(true);
    openEl = el;
    el.classList.add("is-open");
    overlay.classList.add("is-open");
    document.documentElement.style.overflow = "hidden";
    let right = el.classList.contains("sheet-right");
    anim(
      el,
      {
        transform: right
          ? ["translateX(100%)", "translateX(0)"]
          : [
              el.classList.contains("sheet-bottom") && window.innerWidth >= 768
                ? "translate(-50%,100%)"
                : "translateY(100%)",
              window.innerWidth >= 768 && !right
                ? "translate(-50%,0)"
                : "translateY(0)",
            ],
      },
      { duration: 0.5 },
    );
    if (id === "cart-drawer") loadCart();
    let f = $("input,button,a", el);
    if (f && id !== "cart-drawer")
      setTimeout(function () {
        try {
          f.focus({ preventScroll: true });
        } catch (e) {}
      }, 60);
  }
  function closeAll(instant) {
    if (!openEl) return;
    let el = openEl;
    openEl = null;
    overlay.classList.remove("is-open");
    document.documentElement.style.overflow = "";
    let right = el.classList.contains("sheet-right");
    if (instant || reduce) {
      el.classList.remove("is-open");
      el.style.transform = "";
      return;
    }
    let to = right
      ? "translateX(100%)"
      : window.innerWidth >= 768
        ? "translate(-50%,100%)"
        : "translateY(100%)";
    let a = anim(el, { transform: to }, { duration: 0.35 });
    setTimeout(function () {
      el.classList.remove("is-open");
      el.style.transform = "";
    }, 360);
  }
  document.addEventListener("click", function (e) {
    let o = e.target.closest("[data-open]");
    if (o) {
      e.preventDefault();
      openSheet(o.dataset.open);
      return;
    }
    if (e.target.closest("[data-close-all]")) closeAll();
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") closeAll();
  });

  /* ---------- nav shadow ---------- */
  let nav = $("#nav");
  if (nav) {
    let onScroll = function () {
      nav.classList.toggle("is-scrolled", window.scrollY > 8);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  /* ---------- bag ---------- */
  let badge = $("#bag-count");
  function setBadge(n) {
    try {
      localStorage.setItem("bag-count", n);
    } catch (e) {}
    if (!badge) return;
    badge.textContent = n;
    badge.classList.toggle("hidden", !n);
    if (n)
      anim(badge, { transform: ["scale(1.5)", "scale(1)"] }, { duration: 0.4 });
  }
  try {
    let c0 = parseInt(localStorage.getItem("bag-count") || "0", 10);
    if (c0) {
      badge.textContent = c0;
      badge.classList.remove("hidden");
    }
  } catch (e) {}
  function cartHtml(cart) {
    if (!cart.items.length)
      return (
        '<div class="py-16 text-center"><p class="h-md">Your bag is empty.</p><p class="mt-2 text-muted">Find something you like.</p><a class="btn btn-dark mt-6" href="/' +
        CC +
        '/shop/">Shop shoes</a></div>'
      );
    return (
      '<ul class="divide-y divide-line">' +
      cart.items
        .map(function (i) {
          return (
            '<li class="flex gap-4 py-4" data-id="' +
            i.id +
            '"><a href="' +
            esc(i.url) +
            '" class="h-24 w-24 shrink-0 overflow-hidden rounded-2xl" style="background:' +
            esc(i.placeholder_color) +
            '">' +
            (i.image
              ? '<img src="' +
                esc(i.image) +
                '" alt="" class="h-full w-full object-cover">'
              : "") +
            "</a>" +
            '<div class="flex min-w-0 flex-1 flex-col"><p class="truncate text-[15px] font-medium">' +
            esc(i.name) +
            '</p><p class="text-[13px] text-muted">Size ' +
            esc(i.size) +
            (i.color ? " &middot; " + esc(i.color) : "") +
            "</p>" +
            (i.problem
              ? '<p class="text-[13px] text-bad">' + esc(i.problem) + "</p>"
              : "") +
            '<div class="mt-auto flex items-center justify-between"><div class="stepper flex items-center gap-3"><button data-act="dec" aria-label="Fewer">&minus;</button><span class="w-4 text-center text-[15px]">' +
            i.quantity +
            '</span><button data-act="inc" aria-label="More">+</button></div><p class="whitespace-nowrap text-[15px] font-medium">' +
            money(i.line_total) +
            "</p></div></div>" +
            '<button data-act="rm" class="self-start text-[13px] text-muted hover:text-ink" aria-label="Remove">Remove</button></li>'
          );
        })
        .join("") +
      "</ul>"
    );
  }
  function renderCart(cart, target) {
    setBadge(cart.count);
    let drawerBody = $("#cart-body"),
      foot = $("#cart-foot");
    let html = cartHtml(cart);
    [drawerBody, target].forEach(function (b) {
      if (b) b.innerHTML = html;
    });
    if (foot) {
      foot.hidden = !cart.items.length;
      $("#cart-subtotal").textContent = money(cart.subtotal);
      let fd = cart.free_delivery,
        fe = $("#cart-free");
      fe.textContent = fd
        ? fd.remaining > 0
          ? "Add " + money(fd.remaining) + " more for free delivery."
          : "You get free delivery."
        : "";
      $("#cart-checkout").classList.toggle("is-disabled", !cart.all_ok);
    }
    let pageEl = $("#cart-page");
    if (pageEl && target === pageEl && cart.items.length)
      pageEl.insertAdjacentHTML(
        "beforeend",
        '<div class="mt-8 flex items-baseline justify-between border-t border-line pt-6"><span class="text-muted">Subtotal</span><b class="text-[24px]">' +
          money(cart.subtotal) +
          '</b></div><a class="btn btn-primary mt-6 w-full' +
          (cart.all_ok ? "" : " is-disabled") +
          '" href="/' +
          CC +
          '/checkout/">Checkout</a>',
      );
  }
  let lastTarget = null;
  function loadCart(target) {
    lastTarget = target || lastTarget;
    return api("GET", "/api/cart/").then(function (c) {
      renderCart(c, lastTarget);
      return c;
    });
  }
  document.addEventListener("click", function (e) {
    let b = e.target.closest("[data-act]");
    if (!b) return;
    let li = b.closest("li[data-id]");
    if (!li) return;
    let id = li.dataset.id,
      q = parseInt($(".stepper span", li).textContent, 10),
      act = b.dataset.act;
    let p =
      act === "rm"
        ? api("DELETE", "/api/cart/items/" + id + "/")
        : api("PATCH", "/api/cart/items/" + id + "/", {
            quantity: act === "inc" ? q + 1 : q - 1,
          });
    p.then(function (c) {
      if (c.error) toast(c.error);
      if (c.items) renderCart(c, lastTarget);
    });
  });
  let cartPage = $("#cart-page");
  if (cartPage) loadCart(cartPage);
  function addToBag(variantId) {
    return api("POST", "/api/cart/items/", {
      variant_id: variantId,
      quantity: 1,
    }).then(function (c) {
      if (c.items) renderCart(c, lastTarget);
      if (!c._ok) {
        toast(c.error || "Could not add to bag");
        return false;
      }
      openSheet("cart-drawer");
      return true;
    });
  }
  if (!cartPage)
    api("GET", "/api/cart/").then(function (c) {
      setBadge(c.count || 0);
    });

  /* ---------- reveal + parallax ---------- */
  function initMotion() {
    if (!M.inView || !M.animate) {
      document.documentElement.classList.add("reveal-all");
      return;
    }
    window.__motionReady = true;
    if (reduce) {
      document.documentElement.classList.add("reveal-all");
      return;
    }
    let seen = new WeakSet();
    $$(".reveal").forEach(function (el, i) {
      M.inView(
        el,
        function () {
          if (seen.has(el)) return;
          seen.add(el);
          M.animate(
            el,
            {
              opacity: [0, 1],
              transform: ["translateY(28px)", "translateY(0px)"],
            },
            { duration: 0.8, ease: EASE, delay: (i % 4) * 0.06 },
          );
        },
        { margin: "0px 0px -8% 0px" },
      );
    });
    if (M.scroll)
      $$("[data-parallax]").forEach(function (el) {
        M.scroll(
          M.animate(
            el,
            {
              transform: [
                "translateY(24px) scale(1)",
                "translateY(-24px) scale(1.03)",
              ],
            },
            { ease: "linear" },
          ),
          { target: el, offset: ["start end", "end start"] },
        );
      });
    if (M.press)
      $$(".btn").forEach(function (el) {
        M.press(el, function () {
          M.animate(el, { scale: 0.97 }, { duration: 0.15 });
          return function () {
            M.animate(el, { scale: 1 }, { duration: 0.3, ease: EASE });
          };
        });
      });
  }
  if (M.animate) initMotion();
  else window.addEventListener("load", initMotion);
  setTimeout(function () {
    if (!window.__motionReady)
      document.documentElement.classList.add("reveal-all");
  }, 2500);

  /* ---------- shop: filters + show more (server renders HTML, JS swaps it) ---------- */
  let form = $("#filters");
  if (form) {
    let grid = $("#grid"),
      moreWrap = $("#more-wrap"),
      moreBtn = $("#more"),
      countEl = $("#result-count"),
      t;
    function qs(extra) {
      let p = new URLSearchParams(new FormData(form));
      Array.from(p.keys()).forEach(function (k) {
        if (!p.get(k)) p.delete(k);
      });
      Object.keys(extra || {}).forEach(function (k) {
        p.set(k, extra[k]);
      });
      return p;
    }
    function load(page, append) {
      let p = qs({ partial: 1, page: page });
      grid.style.opacity = append ? 1 : 0.4;
      return fetch(location.pathname + "?" + p.toString(), {
        headers: { "X-Requested-With": "fetch" },
      }).then(function (r) {
        let more = r.headers.get("X-Has-More") === "1",
          total = r.headers.get("X-Total");
        return r.text().then(function (h) {
          if (append) grid.insertAdjacentHTML("beforeend", h);
          else grid.innerHTML = h;
          grid.style.opacity = 1;
          watchImages(grid);
          moreWrap.hidden = !more;
          moreBtn.dataset.page = page + 1;
          if (countEl && total)
            countEl.textContent = total + " style" + (total === "1" ? "" : "s");
          $$(".reveal", grid).forEach(function (el) {
            el.style.opacity = 1;
            el.style.transform = "none";
          });
          if (!append) anim(grid, { opacity: [0.4, 1] }, { duration: 0.4 });
        });
      });
    }
    function apply() {
      let p = qs();
      history.replaceState(
        null,
        "",
        location.pathname + (p.toString() ? "?" + p.toString() : ""),
      );
      load(1, false);
    }
    form.addEventListener("change", apply);
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      apply();
    });
    $("#search-input").addEventListener("input", function () {
      clearTimeout(t);
      t = setTimeout(apply, 350);
    });
    moreBtn.addEventListener("click", function () {
      load(parseInt(moreBtn.dataset.page, 10), true);
    });
    if (location.search.indexOf("focus=search") > -1)
      $("#search-input").focus();
  }

  /* ---------- product page ---------- */
  let sizesEl = $("#sizes");
  if (sizesEl && window.PRODUCT) {
    let variants = JSON.parse($("#variants-data").textContent),
      color = ($("#swatches .is-on") || {}).dataset
        ? $("#swatches .is-on").dataset.color
        : (variants[0] || {}).color,
      chosen = null;
    function renderSizes() {
      var list = variants.filter(function (v) {
        return v.color === color;
      });
      sizesEl.innerHTML = list
        .map(function (v) {
          return (
            '<button type="button" role="radio" aria-checked="false" class="chip min-w-[56px]' +
            (v.in_stock ? "" : " is-out") +
            '" data-id="' +
            v.id +
            '" data-size="' +
            esc(v.size) +
            '" data-in="' +
            (v.in_stock ? 1 : 0) +
            '">' +
            esc(v.size) +
            "</button>"
          );
        })
        .join("");
      chosen = null;
    }
    renderSizes();
    sizesEl.addEventListener("click", function (e) {
      let b = e.target.closest(".chip");
      if (!b) return;
      if (b.dataset.in === "0") {
        $("#notify-for").textContent =
          "Size " +
          b.dataset.size +
          " of " +
          window.PRODUCT.name +
          " is sold out. Leave your phone or email and we will tell you when it's back.";
        $("#notify-form").dataset.variant = b.dataset.id;
        openSheet("notify-sheet");
        return;
      }
      $$(".chip", sizesEl).forEach(function (c) {
        c.classList.remove("is-on");
        c.setAttribute("aria-checked", "false");
      });
      b.classList.add("is-on");
      b.setAttribute("aria-checked", "true");
      chosen = b.dataset.id;
      $("#size-error").hidden = true;
      anim(b, { transform: ["scale(.92)", "scale(1)"] }, { duration: 0.3 });
    });
    let sw = $("#swatches");
    if (sw)
      sw.addEventListener("click", function (e) {
        let b = e.target.closest(".swatch");
        if (!b) return;
        $$(".swatch", sw).forEach(function (s) {
          s.classList.remove("is-on");
        });
        b.classList.add("is-on");
        color = b.dataset.color;
        $("#color-name").textContent = color;
        renderSizes();
      });
    $("#add-btn").addEventListener("click", function () {
      if (!chosen) {
        let er = $("#size-error");
        er.hidden = false;
        anim(
          sizesEl,
          {
            transform: [
              "translateX(-6px)",
              "translateX(6px)",
              "translateX(-4px)",
              "translateX(0)",
            ],
          },
          { duration: 0.35 },
        );
        return;
      }
      let btn = this;
      btn.disabled = true;
      addToBag(chosen).then(function () {
        btn.disabled = false;
      });
    });
    $("#notify-form").addEventListener("submit", function (e) {
      e.preventDefault();
      let f = e.target,
        err = $("#notify-error");
      err.hidden = true;
      api("POST", "/api/stock-alerts/", {
        variant_id: f.dataset.variant,
        contact: f.contact.value,
        country: CC,
      }).then(function (r) {
        if (r._ok) {
          closeAll();
          toast("We'll let you know");
          f.reset();
        } else {
          err.textContent = r.error || "Something went wrong";
          err.hidden = false;
        }
      });
    });
    let gal = $("#gallery"),
      dots = $$("#dots .dot");
    if (gal && dots.length)
      gal.addEventListener(
        "scroll",
        function () {
          let i = Math.round(gal.scrollLeft / gal.clientWidth);
          dots.forEach(function (d, k) {
            d.classList.toggle("is-on", k === i);
          });
        },
        { passive: true },
      );
  }

  /* ---------- checkout: live totals, field visibility ---------- */
  let co = $("#checkout-form");
  if (co) {
    let zones = JSON.parse($("#zones-data").textContent),
      C = window.CHECKOUT || {},
      sub = parseInt($("#sum-subtotal").dataset.v, 10);
    function selected(name) {
      let r = co.querySelector('input[name="' + name + '"]:checked');
      return r ? r.value : null;
    }
    function refresh() {
      let z = zones.filter(function (x) {
          return String(x.id) === selected("delivery_zone");
        })[0],
        fee = 0;
      if (z && z.method !== "pickup") {
        fee = z.fee;
        if (C.threshold && sub >= C.threshold) fee = 0;
      }
      $("#sum-fee").textContent = z ? (fee ? money(fee) : "Free") : "-";
      $("#sum-total").textContent = money(sub + fee);
      $("#address-wrap").hidden = !!(z && z.method === "pickup");
      let pm = selected("payment_method"),
        needs =
          (pm && pm !== "cash_on_delivery") ||
          (pm === "cash_on_delivery" && C.deposit > 0);
      $("#mm-wrap").hidden = !needs;
      let n = $("#cod-note");
      if (n) n.hidden = pm !== "cash_on_delivery";
    }
    co.addEventListener("change", refresh);
    refresh();
    co.addEventListener("submit", function () {
      let b = $("#place-btn");
      setTimeout(function () {
        b.disabled = true;
        b.textContent = "Placing order...";
      }, 0);
    });
  }

  /* ---------- pay page: wait for the payment to land ---------- */
  let pay = $("#pay-box");
  if (pay) {
    let poll = setInterval(function () {
      fetch("/api/orders/" + pay.dataset.token + "/")
        .then(function (r) {
          return r.json();
        })
        .then(function (o) {
          if (o.payment_status === "paid" || o.payment_status === "partial") {
            clearInterval(poll);
            location.href = pay.dataset.thanks;
          }
        });
    }, 4000);
  }

  /* ---------- thanks: little tick pop ---------- */
  let tick = $("#tick");
  if (tick)
    anim(
      tick,
      { transform: ["scale(.4)", "scale(1)"], opacity: [0, 1] },
      { duration: 0.7 },
    );
})();
