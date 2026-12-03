"use strict";
(() => {
  // ------------------------------------------------------------------ утилиты
  const JP = /[぀-ヿ一-鿿]/;
  const LS = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } },
  };
  const nf = new Intl.NumberFormat("ru-RU");
  const fmt = (n) => (n == null || isNaN(n) ? "—" : nf.format(Math.round(n)));
  const rub = (n) => fmt(n) + " ₽";
  const $ = (s) => document.querySelector(s);

  function el(tag, props, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return e;
  }
  const imgSrc = (u) => (typeof u === "string" && (u.startsWith("https://") || u.startsWith("data:image/svg+xml")) ? u : "");
  const linkUrl = (u) => (typeof u === "string" && u.startsWith("https://") ? u : "#");

  function img(u, alt, eager) {
    const s = imgSrc(u);
    if (!s) return el("div", { class: "noimg" }, "Нет фото");
    const i = el("img", { src: s, alt: alt || "", referrerpolicy: "no-referrer", loading: eager ? "eager" : "lazy" });
    i.addEventListener("error", () => i.replaceWith(el("div", { class: "noimg" }, "Фото недоступно")));
    return i;
  }

  let toastTimer;
  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (t.hidden = true), 3500);
  }
  function copy(text, okMsg) {
    const done = () => toast(okMsg || "Скопировано");
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, () => window.prompt("Скопируйте:", text));
    else window.prompt("Скопируйте:", text);
  }
  function download(name, text) {
    const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    const a = el("a", { href: url, download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  // ------------------------------------------------------------------ состояние
  let META = null;      // курсы, пресеты архивных линий, значения по умолчанию
  let S = {};           // настройки (хранятся в браузере)
  let FAV = [];         // избранное (хранится в браузере)
  let PRICES = {};      // вручную введённые цены на других площадках
  let renderId = 0;
  const seen = new Map();   // id -> лот из последних списков (для подсказки при открытии карточки)
  const trCache = new Map();
  let trQueue = [];

  async function api(path, body) {
    const r = await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({ settings: S }, body || {})),
    });
    let data;
    try { data = await r.json(); } catch (e) { throw new Error("Сервер вернул не JSON (HTTP " + r.status + ")"); }
    if (r.status === 401 && data.auth) { if (USER) showAuth("Сессия истекла, войдите снова"); throw new Error("Требуется вход"); }
    if (!r.ok) throw new Error(data.error || "HTTP " + r.status);
    return data;
  }
  const rate = () => (META && META.rates.JPY) || 0.52;
  let USER = null, REG_OPEN = true, persistTimer = null, evQueue = [], evTimer = null, chromeReady = false;
  function persist() {
    clearTimeout(persistTimer);
    persistTimer = setTimeout(() => { api("/api/state/save", { favorites: FAV, prices: PRICES }).catch(() => toast("Не удалось сохранить на сервере")); }, 600);
  }
  const saveFav = persist;
  const lite = (it) => ({ id: it.id, name: it.name, price_jpy: it.price_jpy, thumb: it.thumb || "", created_ts: it.created_ts || 0,
    status: it.status || "on_sale", url: it.url, seller_id: it.seller_id || "" });
  function track(type, item, extra) {          // события для рекомендаций: просмотры, переходы на Mercari, «не интересно», поиски
    if (!USER) return;
    evQueue.push(Object.assign({ type }, extra || {}, item ? { item: lite(item) } : {}));
    clearTimeout(evTimer); evTimer = setTimeout(flushEvents, 1500);
  }
  function flushEvents() {
    clearTimeout(evTimer);
    if (!evQueue.length || !USER) return Promise.resolve();
    return api("/api/event", { events: evQueue.splice(0, 50) }).catch(() => {});
  }
  window.addEventListener("pagehide", flushEvents);

  // ------------------------------------------------------------------ избранное
  const isFav = (id) => FAV.some((f) => f.id === id);
  function snap(it) {
    return { id: it.id, name: it.name, price_jpy: it.price_jpy, thumb: it.thumb || "", created_ts: it.created_ts || 0,
      status: it.status || "on_sale", url: it.url, seller_id: it.seller_id || "", saved: Date.now() };
  }
  function normFav(o) {
    if (!o || typeof o.id !== "string" || !/^[A-Za-z0-9_]{3,40}$/.test(o.id) || typeof o.name !== "string") return null;
    return { id: o.id, name: o.name.slice(0, 300), price_jpy: Math.max(0, Number(o.price_jpy) || 0), thumb: imgSrc(o.thumb) ? o.thumb : "",
      created_ts: Number(o.created_ts) || 0, status: o.status === "sold" ? "sold" : "on_sale",
      url: typeof o.url === "string" && o.url.startsWith("https://") ? o.url : "https://jp.mercari.com/item/" + o.id,
      seller_id: String(o.seller_id || ""), saved: Number(o.saved) || Date.now() };
  }
  function mergeFav(list) {
    let added = 0;
    for (const raw of list) {
      const f = normFav(raw);
      if (f && !isFav(f.id)) { FAV.push(f); added++; }
    }
    saveFav();
    return added;
  }
  function heart(it) {
    const b = el("button", { class: "heart" + (isFav(it.id) ? " on" : ""), title: "В избранное", "aria-label": "В избранное" }, "♥");
    b.addEventListener("click", (e) => {
      e.preventDefault(); e.stopPropagation();
      if (isFav(it.id)) FAV = FAV.filter((f) => f.id !== it.id);
      else FAV.push(snap(it));
      saveFav();
      b.classList.toggle("on", isFav(it.id));
      renderTabs();
    });
    return b;
  }

  // ------------------------------------------------------------------ перевод
  const trKey = (t) => S.translate_provider + "|" + S.translate_target + "|" + t;
  function applyTr(e, tr) {
    if (!e.title.isConnected) return;
    e.title.textContent = tr;
    e.orig.textContent = tr !== e.text ? e.text : "";
  }
  async function flushTranslate() {
    const queue = trQueue; trQueue = [];
    if (S.translate_provider === "off") return;
    const need = [...new Set(queue.filter((e) => !trCache.has(trKey(e.text)) && JP.test(e.text)).map((e) => e.text))];
    for (let i = 0; i < need.length; i += 40) {
      const chunk = need.slice(i, i + 40);
      try {
        const r = await api("/api/translate", { texts: chunk });
        chunk.forEach((t, j) => trCache.set(trKey(t), r.texts[j]));
        if (r.error) toast("Перевод: " + r.error);
      } catch (e) { toast("Перевод не выполнен: " + e.message); break; }
    }
    for (const e of queue) { const tr = trCache.get(trKey(e.text)); if (tr) applyTr(e, tr); }
  }

  // ------------------------------------------------------------------ справочник и ссылки
  const LV = { high: ["●", "высокая"], medium: ["◐", "средняя"], low: ["○", "низкая"] };
  const yrs = (a, b) => a + "–" + (b || "н.в.");
  function href(o) {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(o)) {
      if (v == null || v === "" || (Array.isArray(v) && !v.length)) continue;
      p.set(k, Array.isArray(v) ? v.join(",") : v);
    }
    return "#/search" + (p.toString() ? "?" + p : "");
  }
  const brandById = (id) => (META.kb.brands.find((b) => b.id === id) || {}).name || id;
  const designerById = (id) => META.kb.designers.find((d) => d.id === id);
  function designerSources(id, brandId) {
    const d = designerById(id);
    const e = d && (d.eras.find((x) => x.brand_id === brandId) || d.eras[0]);
    return e ? e.sources : [];
  }
  function dzChip(d) {
    const lv = LV[d.level] || LV.low;
    const why = "Достоверность: " + lv[1] + ". " + (d.basis || []).join("; ") + ". Период работы в бренде: " + yrs(d.from, d.to) + ".";
    return el("a", { class: "dz" + (d.level === "low" ? " low" : ""), href: href({ designer: d.id, dbrand: d.brand_id }), title: why },
      el("i", null, lv[0]), d.name + " · " + d.brand);
  }

  // ------------------------------------------------------------------ показы и сверка с Wikipedia
  function showTitle(s) {
    return "Показ " + s.season + " «" + s.name + "»" + (s.official ? "" : " (название неофициальное, принято у коллекционеров)") +
      ". Определён по тексту названия: " + (s.via || "") + ". Достоверность таблицы показов: " + ((LV[s.conf] || LV.low)[1]) + ".";
  }
  const showLine = (s) => el("div", { class: "show", title: showTitle(s) }, el("span", null, "Показ"), s.season + " · «" + s.name + "»" + (s.official ? "" : "*"));
  const VSTAT = { confirmed: ["good", "Подтверждено"], near: ["good", "Совпало с точностью до года"], partial: ["warn", "Подтверждено частично"],
    conflict: ["bad", "Не совпало"], no_data: ["", "Нет данных для сверки"] };
  function verifyWidget(designerId, brandId, label) {
    const out = el("div", { class: "small", style: "margin-top:8px" });
    const btn = el("button", { class: "btn", type: "button", title: "Читает открытые статьи Wikipedia и сравнивает годы; базу знаний не меняет" }, label || "Сверить с Wikipedia");
    btn.addEventListener("click", async () => {
      btn.disabled = true; out.replaceChildren("Запрашиваю Wikipedia…");
      try {
        const r = await api("/api/verify", { designer: designerId, brand: brandId });
        const st = VSTAT[r.status] || VSTAT.no_data;
        out.replaceChildren(
          el("div", null, el("span", { class: "badge " + st[0] }, st[1]), " ", r.text, " (в базе: " + yrs(r.kb.from, r.kb.to) + (r.years.length ? "; годы в статьях: " + r.years.join(", ") : "") + ")"),
          r.evidence.length ? el("ul", { class: "evid" }, r.evidence.map((t) => el("li", null, "«" + t + "»"))) : null,
          r.shows ? el("div", { class: "muted" }, "Названия показов в статье бренда: найдено " + r.shows.found + " из " + r.shows.checked +
            (r.shows.missing.length ? " (не найдены: " + r.shows.missing.join(", ") + ")" : "") + ".") : null,
          el("div", { class: "muted" }, "Статьи: ", r.pages.map((p, i) => el("span", null, i ? ", " : "", el("a", { href: linkUrl(p.url), target: "_blank", rel: "noopener noreferrer" }, p.title))),
            r.notes && r.notes.length ? " · " + r.notes.join("; ") : ""),
          el("div", { class: "muted" }, "Это подсказка для ручной проверки: сверка идёт только по открытой Wikipedia и не меняет нашу базу."));
      } catch (e) { out.replaceChildren(el("div", { class: "warnbox", style: "margin:0" }, "Сверка не удалась: " + e.message)); }
      btn.disabled = false;
    });
    return el("div", null, btn, out);
  }

  // ------------------------------------------------------------------ карточка в списке
  function card(it, opts) {
    opts = opts || {};
    seen.set(it.id, it);
    if (it.name_tr) trCache.set(trKey(it.name), it.name_tr);
    const cached = S.translate_provider === "off" ? "" : trCache.get(trKey(it.name)) || "";
    const title = el("a", { class: "t", href: "#/item/" + encodeURIComponent(it.id) }, cached || it.name);
    const orig = el("div", { class: "o", title: it.name }, cached && cached !== it.name ? it.name : "");
    if (!cached && S.translate_provider !== "off" && JP.test(it.name)) trQueue.push({ text: it.name, title, orig });

    const ovl = el("div", { class: "ovl" });
    if (it.archive) ovl.append(el("span", { class: "badge info" }, "Архив"));
    if (it.discount_pct != null && it.discount_pct >= 20) ovl.append(el("span", { class: "badge good" }, "−" + it.discount_pct + "% к рынку"));
    if (it.status === "sold") ovl.append(el("span", { class: "badge" }, "Продано"));

    const kb = it.kb || {};
    const body = el("div", { class: "b" },
      kb.brand ? el("a", { class: "br", href: href({ brand: kb.brand.id }), style: "text-decoration:none" }, kb.brand.name) : el("div", { class: "br" }, " "),
      title, orig,
      el("div", { class: "price" }, rub(it.price_rub != null ? it.price_rub : it.price_jpy * rate()), el("small", null, "¥" + fmt(it.price_jpy))));
    if (kb.designers && kb.designers.length) body.append(dzChip(kb.designers[0]));
    if (kb.shows && kb.shows.length) body.append(showLine(kb.shows[0]));
    if (it.ship) {
      body.append(el("div", { class: "ship", title: "Оценка по весу вещи (" + it.ship.weight_g + " г, считаем " + it.ship.kg + " кг) и средней цене за кг у перевозчиков" },
        "Доставка в РФ ≈ ", el("b", null, rub(it.ship.rub)),
        it.cost_rub ? el("span", null, " · под ключ ≈ ", el("b", null, rub(it.cost_rub))) : null));
    }
    if (it.market_rub != null) {
      body.append(el("div", { class: "small muted" }, "Рынок ≈ ", el("b", { style: "color:var(--text)" }, rub(it.market_rub)),
        " · " + it.confidence + " (" + it.comps + ")"));
    }
    const tags = el("div", { class: "tags" });
    if (opts.profit && it.profit_rub != null) {
      tags.append(el("span", { class: "badge good" }, "прибыль ≈ " + rub(it.profit_rub)), el("span", { class: "badge" }, "ROI " + it.roi_pct + "%"));
    }
    if (it.fake_risk) tags.append(el("span", { class: "badge bad", title: "Цена сильно ниже рынка у бренда с большим числом подделок" }, "⚠ риск подделки"));
    if (it.age_days != null && it.age_days >= 30) tags.append(el("span", { class: "badge" }, it.age_days + " дн. на сайте"));
    if (tags.children.length) body.append(tags);
    if (opts.reason) body.append(el("div", { class: "small muted" }, "Почему: " + opts.reason));
    const acts = el("div", { class: "acts" },
      el("a", { href: "#/item/" + encodeURIComponent(it.id) }, "Открыть"),
      el("a", { href: linkUrl(it.url), target: "_blank", rel: "noopener noreferrer", title: "Открыть лот на Mercari", onclick: () => track("open", it) }, "Mercari ↗"));
    let c;
    if (opts.dismiss) acts.append(el("button", { type: "button", title: "Не интересно: похожее будем показывать реже", onclick: () => {
      track("hide", it); flushEvents(); c.remove(); toast("Учтём: похожее будем показывать реже"); } }, "✕"));
    body.append(acts);
    c = el("div", { class: "card" },
      el("a", { class: "ph", href: "#/item/" + encodeURIComponent(it.id) }, img(it.thumb, it.name), ovl),
      heart(it), body);
    return c;
  }
  function grid(items, opts, cls) {
    const g = el("div", { class: cls || "grid" });
    items.forEach((it) => g.append(card(it, typeof opts === "function" ? opts(it) : opts)));
    queueMicrotask(flushTranslate);
    return g;
  }

  // ------------------------------------------------------------------ бесконечная прокрутка (как на Avito)
  let observers = [];
  function infinite(host, load, rid, o) {
    o = o || {};
    const g = el("div", { class: "grid" }), sent = el("div", { class: "sentinel" });
    host.append(g, sent);
    const shown = new Set();
    let token = "", busy = false, done = false, first = true, total = 0, fails = 0;
    async function run() {
      if (busy || done || rid !== renderId) return;
      busy = true;
      sent.replaceChildren(el("span", null, first ? "Загрузка…" : "Загружаю ещё…"));
      let r;
      try { r = await load(token, shown); }
      catch (e) {
        busy = false;
        if (rid !== renderId) return;
        fails++;
        sent.replaceChildren(el("div", { style: "color:var(--bad);text-transform:none;font-family:inherit;margin-bottom:8px" }, "Ошибка: " + e.message),
          el("button", { class: "btn", onclick: () => run() }, "Повторить"));
        return;
      }
      busy = false;
      if (rid !== renderId) return;
      fails = 0;
      if (o.onData) o.onData(r, first);
      const fresh = (r.items || []).filter((i) => !shown.has(i.id));
      fresh.forEach((i) => shown.add(i.id));
      total += fresh.length;
      fresh.forEach((i) => g.append(card(i, typeof o.cardOpts === "function" ? o.cardOpts(i) : o.cardOpts)));
      queueMicrotask(flushTranslate);
      token = r.next || "";
      if (!token) {
        done = true;
        sent.replaceChildren(total ? "Это все лоты по запросу (" + total + ")" : (o.empty || "Ничего не найдено"));
        return;
      }
      first = false;
      sent.replaceChildren("");
      setTimeout(check, 50);
    }
    function check() {
      if (done || busy || rid !== renderId || !sent.isConnected) return;
      if (sent.getBoundingClientRect().top < window.innerHeight + 900) run();
    }
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) run(); }, { rootMargin: "900px 0px" });
    io.observe(sent);
    observers.push(io);
    run();
    return { grid: g };
  }

  // ------------------------------------------------------------------ общие блоки
  const view = () => $("#view");
  const loading = (t) => el("div", { class: "loading" }, t || "Загрузка…");
  function errorBox(msg, retry) {
    return el("div", { class: "errbox" }, el("div", null, "Ошибка: " + msg),
      retry ? el("button", { class: "btn", style: "margin-top:10px", onclick: retry }, "Повторить") : null);
  }
  const ageText = (d) => (d == null ? "" : d === 0 ? "сегодня" : d + " дн. назад");
  const stars = (s) => (s ? "★".repeat(Math.round(s)) + "☆".repeat(5 - Math.round(s)) + " " + Number(s).toFixed(1) : "");

  // ------------------------------------------------------------------ поиск
  const SORTS = [["relevance", "По релевантности"], ["new", "Сначала новые"], ["oldest", "Сначала старые"],
    ["cheap", "Дешевле"], ["expensive", "Дороже"], ["popular", "По лайкам"]];
  const TEXT_KEYS = ["brand", "designer", "dbrand", "show", "collection", "cat", "group", "size", "color", "dept"];

  function filtersFromParams(p) {
    const q = p.get("q") || "";
    const f = {
      q, status: p.get("status") === "sold" ? "sold" : "on_sale",
      sort: SORTS.some((s) => s[0] === p.get("sort")) ? p.get("sort") : q ? "relevance" : "new",
      min: p.get("min") || "", max: p.get("max") || "",
      c: (p.get("c") || "").split(",").map(Number).filter((n) => n >= 1 && n <= 6),
      ship: p.get("ship") === "free" ? "free" : "any", ex: p.get("ex") || "", loose: p.get("loose") === "1",
    };
    TEXT_KEYS.forEach((k) => (f[k] = p.get(k) || ""));
    return f;
  }
  function paramsFromFilters(f) {
    const p = new URLSearchParams();
    if (f.q) p.set("q", f.q);
    if (f.status === "sold") p.set("status", "sold");
    if (f.sort && f.sort !== (f.q ? "relevance" : "new")) p.set("sort", f.sort);
    if (f.min) p.set("min", f.min);
    if (f.max) p.set("max", f.max);
    if (f.c.length) p.set("c", f.c.join(","));
    if (f.ship === "free") p.set("ship", "free");
    if (f.ex) p.set("ex", f.ex);
    if (f.loose) p.set("loose", "1");
    TEXT_KEYS.forEach((k) => { if (f[k]) p.set(k, f[k]); });
    return p;
  }
  function serverFilters(f) {
    const r = rate();
    return { status: f.status, sort: f.sort, price_min: f.min ? Math.round(Number(f.min) / r) : null,
      price_max: f.max ? Math.round(Number(f.max) / r) : null, conditions: f.c, shipping: f.ship, exclude: f.ex,
      brand: f.brand, designer: f.designer, designer_brand: f.dbrand, show: f.show, collection: f.collection, cat: f.cat, group: f.group,
      size: f.size, color: f.color, dept: f.dept, loose: f.loose };
  }
  const hasFilter = (f) => !!(f.q || f.min || f.max || f.c.length || f.ship === "free" || f.ex || TEXT_KEYS.some((k) => f[k]));

  function activeChips(f) {
    const kb = META.kb, out = [];
    const drop = (patch) => href_(paramsFromFilters(Object.assign({}, f, patch)));
    const add = (label, patch) => out.push(el("a", { href: drop(patch), title: "Убрать фильтр" }, label));
    if (f.q) add("«" + f.q + "»", { q: "" });
    if (f.collection) add("Подборка: " + ((kb.collections.find((c) => c.id === f.collection) || {}).title || f.collection), { collection: "" });
    if (f.brand) add("Бренд: " + brandById(f.brand), { brand: "" });
    if (f.designer) add("Дизайнер: " + ((designerById(f.designer) || {}).name || f.designer) + (f.dbrand ? " · " + brandById(f.dbrand) : ""), { designer: "", dbrand: "" });
    if (f.show) add("Показ: " + f.show, { show: "" });
    if (f.group) add("Раздел: " + ((kb.groups.find((g) => g.id === f.group) || {}).name || f.group), { group: "" });
    if (f.cat) add("Категория: " + ((kb.groups.flatMap((g) => g.cats).find((c) => c.id === f.cat) || {}).name || f.cat), { cat: "" });
    if (f.dept) add(f.dept === "w" ? "Женское" : "Мужское", { dept: "" });
    if (f.size) add("Размер " + f.size, { size: "" });
    if (f.color) add("Цвет: " + ((kb.colors.find((c) => c.id === f.color) || {}).name || f.color), { color: "" });
    if (f.min || f.max) add("Цена " + (f.min || "0") + "–" + (f.max || "∞") + " ₽", { min: "", max: "" });
    if (f.c.length) add("Состояние: " + f.c.map((i) => META.conditions[i] || i).join(", "), { c: [] });
    if (f.ship === "free") add("Бесплатная доставка по Японии", { ship: "any" });
    return out;
  }
  const href_ = (p) => "#/search" + (p.toString() ? "?" + p.toString() : "");

  function pageHeader(f, host) {
    if (f.q) return;
    const k = f.collection ? ["collection", f.collection] : f.designer ? ["designer", f.designer] : f.brand ? ["brand", f.brand] : null;
    if (!k) return;
    api("/api/page", { kind: k[0], id: k[1] }).then((d) => {
      if (!host.isConnected) return;
      const box = el("div", { class: "phead" }, el("div", { class: "eyebrow" }, { collection: "Подборка", designer: "Дизайнер", brand: "Бренд" }[d.kind]),
        el("h1", null, d.title + (d.ru && d.ru !== d.title ? " · " + d.ru : "")),
        d.about ? el("div", { class: "muted" }, d.about) : null);
      if (d.eras && d.eras.length) {
        const rows = d.eras.map((e) => {
          const lv = LV[e.conf] || LV.low;
          const srcs = (e.sources || []).slice(0, 3).map((u, i) => el("a", { href: linkUrl(u), target: "_blank", rel: "noopener noreferrer" }, "[" + (i + 1) + "]"));
          if (d.kind === "designer") {
            return el("tr", null, el("td", null, el("a", { href: href({ designer: d.id, dbrand: e.brand_id }) }, e.brand)),
              el("td", null, yrs(e.from, e.to)), el("td", null, e.role),
              el("td", null, el("span", { class: "lvl " + e.conf }, lv[0] + " " + lv[1]), " ", srcs));
          }
          return el("tr", null, el("td", null, el("a", { href: href({ designer: e.id, dbrand: d.id }) }, e.designer)),
            el("td", null, yrs(e.from, e.to)), el("td", null, e.role),
            el("td", null, el("span", { class: "lvl " + e.conf }, lv[0] + " " + lv[1]), " ", srcs));
        });
        box.append(el("div", { class: "tw" }, el("table", { class: "t" },
          el("thead", null, el("tr", null, [d.kind === "designer" ? "Бренд" : "Дизайнер", "Годы", "Роль", "Достоверность и источники"].map((h) => el("th", null, h)))),
          el("tbody", null, rows))),
          el("div", { class: "small muted", style: "margin-top:8px" }, "Лот помечается этим дизайнером, если в названии есть его имя, сезон/год из периода работы или название коллекции периода. Это определение по тексту, оно не доказывает подлинность вещи."));
        if (d.kind === "designer") {
          d.eras.filter((e) => e.shows && e.shows.list.length).forEach((e) => box.append(el("details", { class: "panel", style: "margin:12px 0 0" },
            el("summary", null, "Показы " + e.brand + " (" + e.shows.list.length + ") — найти лоты конкретного показа"),
            el("div", { class: "dlist", style: "margin-top:10px" }, e.shows.list.map((x) => el("a", { href: href({ designer: d.id, dbrand: e.brand_id, show: x.key }) }, x.key + " · " + x.name + (x.official ? "" : "*")))),
            el("div", { class: "small muted", style: "margin-top:8px" }, "Таблица составлена по Wikipedia (достоверность: " + (LV[e.shows.conf] || LV.low)[1] + "); * — неофициальное название. ",
              e.shows.sources.slice(0, 3).map((u, i) => el("a", { href: linkUrl(u), target: "_blank", rel: "noopener noreferrer" }, "[" + (i + 1) + "] "))))));
          box.append(el("details", { class: "panel", style: "margin:12px 0 0" }, el("summary", null, "Сверить периоды с Wikipedia"),
            d.eras.map((e) => el("div", { style: "margin-top:12px" }, el("b", null, e.brand + " · " + yrs(e.from, e.to)), verifyWidget(d.id, e.brand_id, "Сверить: " + e.brand)))));
        }
      }
      host.replaceChildren(box);
    }).catch(() => {});
  }

  function filterPanel(f, apply) {
    const kb = META.kb;
    const sel = (opts, value, cb) => {
      const s = el("select", null, opts);
      s.value = value;
      s.addEventListener("change", () => cb(s.value));
      return s;
    };
    const opt = (v, n) => el("option", { value: v }, n);
    const go = (patch) => apply(Object.assign({}, f, patch));
    const sections = [];
    const sec = (title, open, ...kids) => sections.push(el("details", { open: open || null }, el("summary", null, title), ...kids));

    sec("Отдел", f.dept, sel([opt("", "Все"), opt("m", "Мужское"), opt("w", "Женское")], f.dept, (v) => go({ dept: v })),
      el("div", { class: "small muted" }, "Определяется по словам «メンズ/レディース» в названии."));
    const catOpts = [opt("", "Все категории")];
    kb.groups.forEach((g) => { catOpts.push(opt("g:" + g.id, g.name + " (всё)")); g.cats.forEach((c) => catOpts.push(opt(c.id, "— " + c.name))); });
    sec("Категория", f.cat || f.group, sel(catOpts, f.cat || (f.group ? "g:" + f.group : ""),
      (v) => go(v.startsWith("g:") ? { group: v.slice(2), cat: "" } : { cat: v, group: "" })));
    sec("Бренд", f.brand, sel([opt("", "Все бренды"), ...kb.brands.map((b) => opt(b.id, b.name))], f.brand, (v) => go({ brand: v })));
    const eraSel = el("select");
    const fillEras = (did) => {
      const d = designerById(did);
      eraSel.replaceChildren(opt("", "Любой бренд"), ...(d ? d.eras.map((e) => opt(e.brand_id, e.brand + " · " + yrs(e.from, e.to))) : []));
      eraSel.value = f.dbrand || "";
      eraSel.hidden = !d;
    };
    const dsel = sel([opt("", "Любой дизайнер"), ...kb.designers.map((d) => opt(d.id, d.name + (d.ru ? " — " + d.ru : "")))], f.designer, (v) => go({ designer: v, dbrand: "", show: "" }));
    fillEras(f.designer);
    eraSel.addEventListener("change", () => go({ dbrand: eraSel.value, show: "" }));
    const loose = el("input", { type: "checkbox", checked: f.loose });
    loose.addEventListener("change", () => go({ loose: loose.checked }));
    const showSel = el("select");
    const fillShows = () => {
      const d = designerById(f.designer);
      const era = d && (d.eras.find((e) => e.brand_id === f.dbrand) || (d.eras.length === 1 ? d.eras[0] : null));
      const list = (era && era.shows && era.shows.list) || [];
      showSel.replaceChildren(opt("", list.length ? "Любой показ" : "Нет таблицы показов"), ...list.map((x) => opt(x.key, x.key + " · " + x.name + (x.official ? "" : "*"))));
      showSel.value = f.show || ""; showSel.disabled = !list.length;
    };
    fillShows();
    showSel.addEventListener("change", () => go({ show: showSel.value }));
    sec("Дизайнер и эпоха", f.designer, dsel, eraSel,
      el("div", { class: "small muted" }, "Например: Hedi Slimane → Dior Homme покажет вещи Dior эпохи Эди Слимана (2000–2007). Дизайнер выбирается независимо от бренда."),
      el("div", { class: "small muted", style: "margin-top:8px" }, "Показ (сезон коллекции):"), showSel,
      el("div", { class: "small muted" }, "Таблица показов пока есть только у Hedi Slimane → Dior Homme. * — неофициальное название. Показ определяется по сезону (04AW) или названию коллекции в тексте лота."),
      el("label", { class: "chk" }, loose, "Включать предположительные совпадения"));
    sec("Подборка", f.collection, sel([opt("", "Все"), ...kb.collections.map((c) => opt(c.id, c.title))], f.collection, (v) => go({ collection: v })));
    sec("Размер", f.size, sel([opt("", "Любой"), ...kb.sizes.map((s) => opt(s, s))], f.size, (v) => go({ size: v })),
      el("div", { class: "small muted" }, "По размеру в названии лота."));
    sec("Цвет", f.color, sel([opt("", "Любой"), ...kb.colors.map((c) => opt(c.id, c.name))], f.color, (v) => go({ color: v })));
    const minI = el("input", { type: "number", min: "0", placeholder: "от, ₽", value: f.min });
    const maxI = el("input", { type: "number", min: "0", placeholder: "до, ₽", value: f.max });
    [minI, maxI].forEach((i) => { i.addEventListener("keydown", (e) => { if (e.key === "Enter") go({ min: minI.value.trim(), max: maxI.value.trim() }); }); i.addEventListener("change", () => go({ min: minI.value.trim(), max: maxI.value.trim() })); });
    sec("Цена, ₽ (по курсу ЦБ)", f.min || f.max, el("div", { class: "two" }, minI, maxI));
    const conds = Object.entries(META.conditions).map(([id, name]) => {
      const c = el("input", { type: "checkbox", value: id, checked: f.c.includes(Number(id)) });
      c.addEventListener("change", () => go({ c: [...(c.closest("details").querySelectorAll("input:checked"))].map((x) => Number(x.value)) }));
      return el("label", { class: "chk" }, c, name);
    });
    sec("Состояние", f.c.length, conds);
    const shipC = el("input", { type: "checkbox", checked: f.ship === "free" });
    shipC.addEventListener("change", () => go({ ship: shipC.checked ? "free" : "any" }));
    sec("Доставка по Японии", f.ship === "free", el("label", { class: "chk" }, shipC, "Бесплатная (платит продавец)"));
    const exI = el("input", { type: "text", placeholder: "слова через пробел", value: f.ex });
    exI.addEventListener("keydown", (e) => { if (e.key === "Enter") go({ ex: exI.value.trim() }); });
    exI.addEventListener("change", () => go({ ex: exI.value.trim() }));
    sec("Исключить слова", f.ex, exI);
    return el("aside", { class: "filters", id: "filters" }, ...sections,
      el("a", { class: "btn", style: "margin-top:14px", href: "#/search" + (f.q ? "?q=" + encodeURIComponent(f.q) : "") }, "Сбросить фильтры"));
  }

  async function viewSearch(params, rid) {
    const f = filtersFromParams(params);
    $("#search-input").value = f.q;
    const root = view(); root.replaceChildren();
    const apply = (nf) => { location.hash = href_(paramsFromFilters(nf)); };
    const panel = filterPanel(f, apply);
    const statusLink = (st, name) => el("a", { href: href_(paramsFromFilters(Object.assign({}, f, { status: st }))), class: f.status === st ? "on" : "" }, name);
    const sortS = el("select", null, SORTS.map(([v, n]) => el("option", { value: v, selected: v === f.sort }, n)));
    sortS.addEventListener("change", () => apply(Object.assign({}, f, { sort: sortS.value })));
    const info = el("div", { class: "small muted", style: "margin-bottom:10px" });
    const results = el("div");
    const head = el("div", { class: "bar" },
      el("div", { class: "row" }, el("div", { class: "seg" }, statusLink("on_sale", "В продаже"), statusLink("sold", "Проданные"))),
      el("div", { class: "row" }, sortS, el("button", { class: "btn fbtn", onclick: () => panel.classList.toggle("open") }, "Фильтры")));
    const phost = el("div");
    const chips = activeChips(f);
    root.append(el("div", { class: "layout" }, panel, el("div", null, phost, head, chips.length ? el("div", { class: "active" }, chips) : null, info, results)));
    pageHeader(f, phost);
    if (!hasFilter(f)) {
      results.append(el("div", { class: "empty" }, "Введите запрос или выберите фильтры слева: бренд, дизайнера, категорию.",
        el("div", { class: "chips", style: "justify-content:center;margin-top:16px" },
          META.presets.map((p) => el("a", { class: "chip", href: "#/search?q=" + encodeURIComponent(p.queries[0]) }, p.name)))));
      return;
    }
    if (f.q) track("search", null, { query: f.q });
    infinite(results, (token) => api("/api/search", { q: f.q, filters: serverFilters(f), token }), rid, {
      empty: "Ничего не найдено. Попробуйте другой запрос, включите «предположительные совпадения» или сбросьте фильтры.",
      onData: (r, first) => {
        if (r.note) info.textContent = r.note;
        else if (first && !f.q && !f.collection) info.textContent = "Рыночная цена считается по проданным лотам; введите запрос, чтобы сравнение было точнее.";
      },
    });
  }

  // ------------------------------------------------------------------ список дизайнеров и брендов
  function viewDesigners() {
    const root = view(); root.replaceChildren(el("h2", null, "Все дизайнеры"),
      el("p", { class: "muted", style: "margin-top:-6px;max-width:760px" }, "Периоды работы дизайнеров в брендах собраны из нескольких открытых источников (Wikipedia, Vogue, Business of Fashion и гайды Grailed); у каждого периода указана достоверность и ссылки. Выберите дизайнера и бренд, чтобы увидеть только вещи этой эпохи."));
    META.kb.designers.forEach((d) => {
      root.append(el("div", { class: "panel" }, el("h3", { style: "text-transform:none;font-family:inherit;font-size:17px" }, el("a", { href: href({ designer: d.id }) }, d.name), d.ru ? el("span", { class: "muted" }, " · " + d.ru) : null),
        el("div", { class: "tw" }, el("table", { class: "t" }, el("tbody", null, d.eras.map((e) => {
          const lv = LV[e.conf] || LV.low;
          return el("tr", null, el("td", null, el("a", { href: href({ designer: d.id, dbrand: e.brand_id }) }, e.brand)), el("td", null, yrs(e.from, e.to)), el("td", null, e.role),
            el("td", null, el("span", { class: "lvl " + e.conf }, lv[0] + " " + lv[1]), " ", (e.sources || []).slice(0, 3).map((u, i) => el("a", { href: linkUrl(u), target: "_blank", rel: "noopener noreferrer" }, "[" + (i + 1) + "] "))));
        }))))));
    });
  }
  function viewBrands() {
    const root = view(); root.replaceChildren(el("h2", null, "Все бренды"),
      el("div", { class: "dlist" }, META.kb.brands.map((b) => el("a", { href: href({ brand: b.id }) }, b.name))));
  }

  // ------------------------------------------------------------------ карточка лота
  function gallery(photos, alt) {
    const list = photos.filter((p) => imgSrc(p));
    if (!list.length) return el("div", { class: "gal" }, el("div", { class: "g-main" }, el("div", { class: "noimg" }, "Нет фото")));
    let idx = 0;
    const main = el("div", { class: "g-main", title: "Нажмите, чтобы листать" });
    const thumbs = list.map((p, i) => el("button", { type: "button", "aria-label": "Фото " + (i + 1), onclick: () => show(i) }, img(p, "", true)));
    function show(i) {
      idx = i; main.replaceChildren(img(list[i], alt, true));
      thumbs.forEach((t, j) => t.classList.toggle("on", j === i));
    }
    main.addEventListener("click", () => show((idx + 1) % list.length));
    show(0);
    return el("div", { class: "gal" }, main, list.length > 1 ? el("div", { class: "g-th" }, thumbs) : null);
  }

  function platformsPanel(d) {
    const it = d.item;
    const cost = it.cost_rub;
    const fee = (d.fee_pct || 0) / 100;
    const avgLine = el("div", { class: "infobox", style: "margin:0 0 12px" }, "Считаю среднюю рыночную цену…");
    const sums = el("div", { class: "small", style: "margin-top:10px" });
    const entries = [];
    const ctl = {};
    const tbody = el("tbody");
    const refresh = () => {
      const filled = entries.filter((e) => e.rev != null);
      if (!filled.length) {
        avgLine.replaceChildren("Средняя рыночная цена: данных пока нет. Подождите загрузки или впишите цены вручную (кнопка «Открыть поиск»).");
        sums.textContent = ""; return;
      }
      const avg = filled.reduce((x, e) => x + e.priceRub, 0) / filled.length;
      avgLine.replaceChildren(el("b", null, "Средняя рыночная цена ≈ " + rub(avg)), " — по площадкам: " +
        filled.map((e) => e.name.split(" (")[0] + " " + rub(e.priceRub)).join(" · "));
      const top = filled.reduce((x, y) => (y.rev > x.rev ? y : x));
      sums.replaceChildren("Лучший вариант для перепродажи: ", el("b", null, top.name.split(" (")[0]), " — выручка после комиссии ≈ " + rub(top.rev) +
        ", прибыль ≈ ", el("b", { class: top.rev - cost >= 0 ? "pos" : "neg" }, rub(top.rev - cost)));
    };
    d.platforms.forEach((p) => {
      const key = it.id + "|" + p.id;
      const isMerc = p.id === "mercari";
      const unit = isMerc ? "JPY" : p.cur;
      const start = isMerc ? it.market_jpy : PRICES[key];
      const input = el("input", { type: "number", min: "0", step: "any", placeholder: unit, value: start != null ? start : "", disabled: isMerc && it.market_jpy != null });
      const rubCell = el("td", { class: "num" }), revCell = el("td", { class: "num" }), profCell = el("td", { class: "num" });
      const hint = el("div", { class: "small muted" }, isMerc
        ? (it.market_jpy != null ? "авто: медиана проданных лотов (" + it.confidence + ", " + it.comps + " шт.)" : "нет данных: мало очень похожих проданных лотов")
        : p.id === "taobao" ? "автоматически недоступен (вход и капча): впишите цену вручную" : "загружаю цены объявлений…");
      const entry = { name: p.name, rev: null, priceRub: null };
      entries.push(entry);
      const recalc = () => {
        const v = Number(input.value);
        if (!input.value || !(v > 0)) { rubCell.textContent = revCell.textContent = profCell.textContent = "—"; profCell.className = "num"; entry.rev = entry.priceRub = null; return; }
        const priceRub = v * (d.rates[unit] || 1);
        const rev = isMerc ? priceRub * d.multiplier * (1 - fee) : priceRub * (1 - fee);
        const profit = rev - cost;
        entry.priceRub = priceRub; entry.rev = rev;
        rubCell.textContent = rub(priceRub); revCell.textContent = rub(rev);
        profCell.textContent = rub(profit); profCell.className = "num " + (profit >= 0 ? "pos" : "neg");
      };
      input.addEventListener("input", () => {
        if (!isMerc) { if (input.value) PRICES[key] = Number(input.value); else delete PRICES[key]; persist(); }
        recalc(); refresh();
      });
      ctl[p.id] = { input, hint, recalc, manual: !isMerc && PRICES[key] != null };
      recalc();
      tbody.append(el("tr", null,
        el("td", null, el("b", null, p.name), hint),
        el("td", null, el("a", { class: "btn", href: linkUrl(p.url), target: "_blank", rel: "noopener noreferrer", title: "Запрос: " + p.query }, "Открыть поиск ↗")),
        el("td", null, input, " ", el("span", { class: "muted small" }, unit)), rubCell, revCell, profCell));
    });
    refresh();

    // автоматический сбор цен объявлений на других площадках
    const ask = d.platforms.filter((p) => p.id !== "mercari" && p.id !== "taobao").map((p) => ({ id: p.id, query: p.query }));
    api("/api/market", { platforms: ask }).then((r) => {
      r.results.forEach((m) => {
        const c = ctl[m.id]; if (!c) return;
        if (m.ok) {
          c.hint.textContent = "авто: медиана " + m.count + " объявлений (" + fmt(m.min) + "–" + fmt(m.max) + " " + m.cur + "), цены предложения";
          if (!c.manual) { c.input.value = Math.round(m.median); c.recalc(); }
          else c.hint.textContent += " · используется ваша цена";
        } else c.hint.textContent = "авто не получилось: " + m.error + ". Впишите цену вручную";
      });
      refresh();
    }).catch((e) => ask.forEach((p) => { ctl[p.id].hint.textContent = "авто не получилось: " + e.message; }));

    return el("div", { class: "panel" },
      el("h3", null, "Рыночная стоимость на других площадках"),
      avgLine,
      el("div", { class: "tw" }, el("table", { class: "t" },
        el("thead", null, el("tr", null, ["Площадка", "Поиск", "Цена", "В рублях", "Выручка*", "Прибыль"].map((h, i) => el("th", { class: i > 2 ? "num" : "" }, h)))), tbody)),
      sums,
      el("p", { class: "small muted", style: "margin-bottom:0" }, "Цены с Avito и Vestiaire — это цены предложения в объявлениях (не завершённых продаж); у Mercari — цены проданных. Сайты могут блокировать автоматические запросы: тогда впишите цену вручную. * После комиссии площадки перепродажи (" + d.fee_pct +
        "%). Прибыль = выручка − себестоимость лота (" + rub(cost) + "). Для Mercari учтён коэффициент перепродажи из настроек. Курсы: ЦБ РФ."));
  }

  async function viewItem(id, rid) {
    const root = view(); root.replaceChildren(loading());
    const h = seen.get(id) || FAV.find((f) => f.id === id) || {};
    let d;
    try {
      d = await api("/api/item", { id, hint: { name: h.name, price_jpy: h.price_jpy, thumb: h.thumb, status: h.status, created_ts: h.created_ts } });
    } catch (e) { if (rid !== renderId) return; root.replaceChildren(backBtn(), errorBox(e.message, () => viewItem(id, rid))); return; }
    if (rid !== renderId) return;
    const it = d.item, dt = d.detail, sel = dt.seller || {};
    seen.set(it.id, Object.assign({ seller_id: sel.id || "" }, it));
    track("view", Object.assign({ seller_id: sel.id || "" }, it));
    const trOn = S.translate_provider !== "off";
    const title = trOn && it.name_tr ? it.name_tr : it.name;

    const favBtn = el("button", { class: "btn" }, isFav(it.id) ? "♥ В избранном" : "♡ В избранное");
    favBtn.addEventListener("click", () => {
      if (isFav(it.id)) FAV = FAV.filter((f) => f.id !== it.id); else FAV.push(snap(Object.assign({ seller_id: sel.id || "" }, it)));
      saveFav(); favBtn.textContent = isFav(it.id) ? "♥ В избранном" : "♡ В избранное"; renderTabs();
    });
    const cb = it.cost;
    const kv = [];
    const add = (k, v) => { if (v !== "" && v != null) kv.push(el("dt", null, k), el("dd", null, v)); };
    add("Состояние", dt.condition_tr || dt.condition);
    add("Категория", dt.category_tr || dt.category);
    add("Бренд", dt.brand);
    add("Размер", it.kb && it.kb.size);
    add("Доставка", dt.shipping_tr || dt.shipping_payer);
    add("Выставлен", ageText(it.age_days));
    add("Лайки / комментарии", dt.likes || dt.comments ? dt.likes + " / " + dt.comments : "");
    add("Статус", it.status === "sold" ? "Продан" : "В продаже");

    const tags = el("div", { class: "tags", style: "margin:8px 0" });
    if (it.archive) tags.append(el("span", { class: "badge info" }, "Архив: " + it.archive.brand));
    if (it.discount_pct != null) tags.append(el("span", { class: "badge " + (it.discount_pct >= 20 ? "good" : it.discount_pct < 0 ? "warn" : "") }, it.discount_pct >= 0 ? "−" + it.discount_pct + "% к рынку" : "дороже рынка на " + -it.discount_pct + "%"));
    if (it.fake_risk) tags.append(el("span", { class: "badge bad" }, "⚠ риск подделки"));
    const kbBox = el("div", { style: "margin:8px 0;display:flex;gap:6px;flex-wrap:wrap;align-items:center" });
    if (it.kb && it.kb.brand) kbBox.append(el("a", { class: "dz", href: href({ brand: it.kb.brand.id }) }, it.kb.brand.name));
    (d.kb_full.designers || []).slice(0, 2).forEach((x) => kbBox.append(dzChip(x)));

    const sellerBox = sel.id ? el("a", { class: "seller", href: "#/seller/" + encodeURIComponent(sel.id) },
      el("div", { class: "av" }, img(sel.photo, sel.name)),
      el("div", null, el("b", null, sel.name || "Продавец"),
        el("div", { class: "small muted" }, [sel.good != null ? "👍 " + sel.good : "", sel.bad != null ? "👎 " + sel.bad : "", sel.num_items != null ? sel.num_items + " лотов" : "", stars(sel.score)].filter(Boolean).join(" · ")),
        el("div", { class: "small", style: "color:var(--info)" }, "Профиль продавца и его лоты →"))) : null;

    const infoCol = el("div", { class: "info" },
      el("h1", null, title),
      title !== it.name ? el("div", { class: "orig" }, it.name) : null,
      el("div", { class: "big" }, rub(it.price_rub), el("small", null, "¥" + fmt(it.price_jpy))),
      tags, kbBox,
      el("div", { class: "row" },
        el("a", { class: "btn primary", href: linkUrl(it.url), target: "_blank", rel: "noopener noreferrer", onclick: () => track("open", it) }, "Открыть в Mercari ↗"),
        favBtn,
        el("button", { class: "btn", onclick: () => copy(location.href, "Ссылка на лот в приложении скопирована") }, "Копировать ссылку")),
      el("dl", { class: "kv" }, kv),
      sellerBox);

    const archiveNote = it.archive ? el("div", { class: it.fake_risk ? "errbox" : "warnbox" },
      el("b", null, "Архивная вещь: " + it.archive.brand + ". "),
      it.archive.years.length ? "Годы в названии: " + it.archive.years.join(", ") + ". " : "Эпоха определена по ключевым словам названия. ",
      it.archive.fake_risk ? "У этой линии много подделок, подлинность по названию не проверить: сравните бирки, фурнитуру и швы на фото, посмотрите рейтинг продавца. " : "",
      it.fake_risk ? "Цена сильно ниже рынка — повод для особой осторожности." : "") : null;

    const sh = d.ship;
    const carrierRows = sh.by_carrier.map((c) => el("tr", null,
      el("td", null, c.name, c.kind === "freight" ? el("span", { class: "muted small" }, " (только для справки)") : null),
      el("td", { class: "num" }, c.per_kg + " ₽/кг"), el("td", { class: "num" }, c.days || "—"), el("td", { class: "num" }, rub(c.rub))));
    const econ = el("div", { class: "panel" },
      el("h3", null, "Сколько стоит довезти в Россию"),
      el("table", { class: "t" }, el("tbody", null,
        [["Цена лота", cb.item], ["Доставка по Японии", cb.domestic], ["Комиссия посредника", cb.proxy], ["Доставка Япония → РФ (оценка)", cb.shipping]]
          .map(([k, v]) => el("tr", null, el("td", null, k), el("td", { class: "num" }, rub(v)))),
        el("tr", null, el("td", null, el("b", null, "Себестоимость")), el("td", { class: "num" }, el("b", null, rub(cb.total)))),
        it.market_rub != null ? el("tr", null, el("td", null, "Рыночная цена (проданные на Mercari)"), el("td", { class: "num" }, rub(it.market_rub))) : null,
        it.profit_rub != null ? el("tr", null, el("td", null, "Ожидаемая прибыль"), el("td", { class: "num " + (it.profit_rub >= 0 ? "pos" : "neg") }, rub(it.profit_rub) + " (ROI " + it.roi_pct + "%)")) : null)),
      el("details", { style: "margin-top:12px" }, el("summary", { class: "small", style: "cursor:pointer" },
        "Как посчитана доставка: " + sh.weight_g + " г → " + sh.kg + " кг, диапазон " + rub(sh.low) + "–" + rub(sh.high)),
        el("p", { class: "small muted" }, "Вес оценён по типу вещи (" + d.kb_full.weight_note + "), округлён вверх до 0,5 кг. " +
          (sh.auto ? "Цена за кг: среднее по перевозчикам ≈ " + sh.per_kg + " ₽/кг плюс " + sh.handling + " ₽ за приёмку и перевозку по РФ."
            : "Используется ваша ставка " + sh.per_kg + " ₽/кг из настроек.")),
        sh.by_carrier.length ? el("div", { class: "tw" }, el("table", { class: "t" },
          el("thead", null, el("tr", null, ["Перевозчик", "Ставка", "Дней", "Итого за вещь"].map((h, i) => el("th", { class: i ? "num" : "" }, h)))), el("tbody", null, carrierRows))) : null,
        el("p", { class: "small muted" }, "Японская почта не отправляет посылки в Россию с 2022 года, поэтому берутся ставки частных посредников; это оценка, не оферта. Свою ставку за кг можно задать в «Настройках». Пошлины в расчёт не входят.")));

    // описание: перевод / оригинал
    const descBox = el("div", { class: "desc" });
    const hasTr = trOn && dt.description_tr && dt.description_tr !== dt.description;
    const showDesc = (mode) => { descBox.textContent = (mode === "tr" ? dt.description_tr : dt.description) || "Описание недоступно"; tabsD.forEach(([m, b]) => b.classList.toggle("on", m === mode)); };
    const tabsD = hasTr ? [["tr", el("a", { href: "javascript:void(0)", onclick: () => showDesc("tr") }, "Перевод")], ["orig", el("a", { href: "javascript:void(0)", onclick: () => showDesc("orig") }, "Оригинал")]] : [];
    const descPanel = el("div", { class: "panel" }, el("h3", null, "Описание"),
      hasTr ? el("div", { class: "seg", style: "margin-bottom:10px" }, tabsD.map((t) => t[1])) : null, descBox);
    showDesc(hasTr ? "tr" : "orig");

    const notes = [];
    if (d.partial) notes.push(el("div", { class: "warnbox" }, "Полные данные лота не загрузились (" + d.error + "). Показаны данные из списка."));
    if (d.tr_error) notes.push(el("div", { class: "warnbox" }, "Перевод: " + d.tr_error));

    const dzPanel = (d.kb_full.designers || []).length ? el("div", { class: "panel src" }, el("h3", null, "Дизайнер и эпоха"),
      d.kb_full.designers.map((x) => {
        const lv = LV[x.level] || LV.low;
        const srcs = designerSources(x.id, x.brand_id);
        return el("div", { style: "margin-bottom:10px" },
          el("div", null, el("b", null, x.name), " — ", x.role || "дизайнер", ", ", x.brand, " (", yrs(x.from, x.to), ")"),
          el("div", { class: "small" }, "Достоверность определения: ", el("span", { class: "lvl " + x.level }, lv[0] + " " + lv[1]), " — ", (x.basis || []).join("; ")),
          el("div", { class: "small muted" }, "Период работы дизайнера подтверждён источниками: ", (x.src_conf === "high" ? "несколько независимых" : x.src_conf === "medium" ? "частично" : "мало данных"), ". ",
            srcs.slice(0, 4).map((u, i) => el("span", null, el("a", { href: linkUrl(u), target: "_blank", rel: "noopener noreferrer" }, "[" + (i + 1) + "]"), " "))),
          (d.kb_full.shows || []).filter((s) => s.designer_id === x.id && s.brand_id === x.brand_id).map((s) => el("div", { class: "small", style: "margin-top:4px" },
            el("b", null, "Показ: "), s.season + " «" + s.name + "»" + (s.official ? "" : " (неофициальное название)"), el("span", { class: "muted" }, " — определено: " + s.via + "; "),
            el("a", { href: href({ designer: s.designer_id, dbrand: s.brand_id, show: s.season }) }, "все лоты этого показа"))),
          verifyWidget(x.id, x.brand_id));
      }),
      el("div", { class: "small muted" }, "Метка ставится по тексту названия лота. Подлинность вещи она не подтверждает: сверяйте бирки и фото.")) : null;

    root.replaceChildren(backBtn(), ...notes, el("div", { class: "item" }, gallery(dt.photos && dt.photos.length ? dt.photos : [it.thumb], title), infoCol),
      archiveNote, dzPanel, descPanel, econ, platformsPanel(d), similarTabs(it, sel, rid));
  }

  function similarTabs(it, sel, rid) {
    const kb = it.kb || {};
    const tabs = [["similar", "Похожие товары", true], ["seller", "Другие лоты продавца", !!sel.id],
      ["brand", "Бренд" + (kb.brand ? ": " + kb.brand.name : ""), !!kb.brand],
      ["designer", "Дизайнер" + (kb.designers && kb.designers[0] ? ": " + kb.designers[0].name : ""), !!(kb.designers && kb.designers.length)],
      ["cat", "Эта категория" + (kb.cat_name ? ": " + kb.cat_name : ""), !!kb.cat]].filter((t) => t[2]);
    const bar = el("div", { class: "tabsbar" }), host = el("div");
    let current = "";
    const open = (id) => {
      if (id === current) return;
      current = id;
      [...bar.children].forEach((b, i) => b.classList.toggle("on", tabs[i][0] === id));
      host.replaceChildren();
      infinite(host, (token) => api("/api/similar", { tab: id, name: it.name, id: it.id, seller_id: sel.id || "", token }), rid,
        { empty: "В этой вкладке ничего не нашлось." });
    };
    tabs.forEach(([id, name]) => bar.append(el("button", { type: "button", onclick: () => open(id) }, name)));
    const wrap = el("div", null, bar, host);
    open("similar");
    return wrap;
  }
  function backBtn() {
    return el("button", { class: "btn", style: "margin-bottom:14px", onclick: () => (history.length > 1 ? history.back() : (location.hash = "#/search")) }, "← Назад");
  }

  // ------------------------------------------------------------------ продавец
  async function viewSeller(id, rid) {
    const root = view(); root.replaceChildren(loading());
    let d;
    try { d = await api("/api/seller", { id }); }
    catch (e) { if (rid !== renderId) return; root.replaceChildren(backBtn(), errorBox(e.message, () => viewSeller(id, rid))); return; }
    if (rid !== renderId) return;
    const p = d.profile;
    const intro = S.translate_provider !== "off" && p.intro_tr ? p.intro_tr : p.intro;
    root.replaceChildren(backBtn(),
      el("div", { class: "panel sp" },
        el("div", { class: "av" }, img(p.photo, p.name, true)),
        el("div", { style: "flex:1;min-width:240px" },
          el("h2", { style: "margin-bottom:4px" }, p.name || "Продавец"),
          el("div", { class: "stats" },
            p.good != null ? el("span", null, "👍 " + p.good) : null, p.normal != null ? el("span", null, "😐 " + p.normal) : null,
            p.bad != null ? el("span", null, "👎 " + p.bad) : null, p.num_items != null ? el("span", null, p.num_items + " лотов") : null,
            p.followers != null ? el("span", null, p.followers + " подписчиков") : null, p.score ? el("span", null, stars(p.score)) : null),
          intro ? el("p", { class: "desc muted", style: "margin:8px 0" }, intro) : null,
          p.url ? el("a", { class: "btn", href: linkUrl(p.url), target: "_blank", rel: "noopener noreferrer" }, "Профиль в Mercari ↗") : null)),
      d.note ? el("div", { class: "warnbox" }, d.note) : null,
      el("h3", null, "Лоты продавца"),
      d.items.length ? grid(d.items) : el("div", { class: "empty" }, "У продавца нет активных лотов."),
      d.next ? el("p", { class: "small muted" }, "Показаны первые лоты. Остальные смотрите в профиле на Mercari.") : null);
  }

  // ------------------------------------------------------------------ избранное
  const BOOKMARKLET = "javascript:(()=>{const ids=[...new Set([...document.querySelectorAll('a[href*=\"/item/m\"]')].map(a=>(a.getAttribute('href').match(/m\\d{9,14}/)||[])[0]).filter(Boolean))];const t=ids.join('\\n');(navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(()=>alert('Скопировано лотов: '+ids.length+'. Вставьте их в приложение.'),()=>prompt('Скопируйте ID лотов:',t));})()";

  async function importText(text, box) {
    text = text.trim();
    if (!text) { toast("Поле пустое"); return; }
    try {
      let added = 0;
      if (text[0] === "[" || text[0] === "{") {
        let data;
        try { data = JSON.parse(text); } catch (e) { toast("Не удалось разобрать JSON"); return; }
        added = mergeFav(Array.isArray(data) ? data : data.favorites || []);
      } else {
        box.disabled = true;
        const r = await api("/api/import", { text });
        added = mergeFav(r.items.map((i) => ({ ...i, thumb: i.thumb })));
        if (r.errors.length) toast("Часть лотов не загрузилась: " + r.errors[0]);
      }
      toast("Добавлено в избранное: " + added); renderTabs(); route();
    } catch (e) { toast("Ошибка импорта: " + e.message); }
    finally { box.disabled = false; }
  }

  async function viewFav() {
    const root = view(); root.replaceChildren();
    const items = FAV.slice().sort((a, b) => b.saved - a.saved).map((f) => Object.assign({}, f, { price_rub: Math.round(f.price_jpy * rate()) }));
    const importBox = el("textarea", { class: "code", placeholder: "Вставьте ссылки/ID лотов Mercari (по одному на строку) или JSON из экспорта" });
    const actions = el("div", { class: "row" },
      el("button", { class: "btn", onclick: () => download("mercari-favorites.json", JSON.stringify(FAV, null, 2)), disabled: !FAV.length }, "Экспорт в файл"),
      el("button", { class: "btn", onclick: () => copy(JSON.stringify(FAV), "Избранное скопировано"), disabled: !FAV.length }, "Копировать как текст"),
      el("button", { class: "btn", onclick: async (e) => {
        e.target.disabled = true; toast("Обновляю цены…");
        try {
          const r = await api("/api/import", { text: FAV.map((f) => f.id).join(" ") });
          const fresh = new Map(r.items.map((i) => [i.id, i]));
          FAV = FAV.map((f) => (fresh.has(f.id) ? Object.assign(f, { price_jpy: fresh.get(f.id).price_jpy, status: fresh.get(f.id).status, thumb: fresh.get(f.id).thumb || f.thumb }) : f));
          saveFav(); toast("Цены обновлены" + (r.errors.length ? " (часть лотов недоступна)" : "")); route();
        } catch (err) { toast("Не удалось обновить: " + err.message); e.target.disabled = false; }
      }, disabled: !FAV.length }, "Обновить цены"),
      el("button", { class: "btn", onclick: () => { if (confirm("Очистить всё избранное?")) { FAV = []; saveFav(); renderTabs(); route(); } }, disabled: !FAV.length }, "Очистить"));

    const sync = el("div", { class: "panel" },
      el("h3", null, "Перенос и синхронизация"),
      el("p", { class: "small muted" }, "Избранное хранится в вашем аккаунте приложения и доступно на любом устройстве после входа; экспорт в файл пригодится как резервная копия. Вход в аккаунт Mercari из стороннего приложения невозможен: у Mercari нет открытого API, а вводить пароль от Mercari в чужое приложение небезопасно, поэтому приложение его не запрашивает."),
      el("h4", { style: "margin:14px 0 6px" }, "Импорт ваших «лайков» из Mercari"),
      el("ol", { class: "small muted", style: "margin:0 0 10px;padding-left:20px" },
        el("li", null, "Перетащите кнопку ниже на панель закладок браузера (или скопируйте код и создайте закладку вручную)."),
        el("li", null, "Откройте в Mercari (залогиненным) страницу ваших лайков и прокрутите её вниз, чтобы подгрузились все лоты."),
        el("li", null, "Нажмите закладку: ID лотов скопируются. Вставьте их в поле ниже и нажмите «Импортировать».")),
      el("div", { class: "row", style: "margin-bottom:10px" },
        el("a", { class: "btn good", href: BOOKMARKLET, onclick: (e) => { e.preventDefault(); toast("Перетащите кнопку на панель закладок"); } }, "Скопировать ID из Mercari"),
        el("button", { class: "btn", onclick: () => copy(BOOKMARKLET, "Код закладки скопирован") }, "Копировать код закладки")),
      importBox,
      el("div", { class: "row", style: "margin-top:8px" }, el("button", { class: "btn primary", onclick: (e) => importText(importBox.value, e.target) }, "Импортировать"),
        el("span", { class: "small muted" }, "Закладка работает по разметке страницы Mercari и может перестать работать, если сайт изменится; тогда вставьте ссылки на лоты вручную.")));

    root.append(el("div", { class: "bar" }, el("h2", { style: "margin:0" }, "Избранное (" + FAV.length + ")"), actions),
      items.length ? grid(items) : el("div", { class: "empty" }, "Пока пусто. Нажмите ♥ на любом лоте."), sync);
  }

  // ------------------------------------------------------------------ архивные находки
  const ARCH_SORTS = [["profit", "Сначала самая большая прибыль"], ["discount", "Сначала самая большая скидка"], ["roi", "Сначала самый высокий ROI"],
    ["new", "Сначала новые лоты"], ["cheap", "Сначала дешёвые"]];
  const ARCH_KEYS = { preset: "preset", designer: "designer", cat: "cat", year: "year", sort: "sort", disc: "min_discount", profit: "min_profit", maxp: "max_price" };
  function archiveFromParams(p) {
    const g = (k) => p.get(k) || "";
    return { preset: g("preset"), designer: g("designer"), cat: g("cat"), year: g("year"), sort: g("sort") || "profit", disc: g("disc"), profit: g("profit"),
      maxp: g("maxp"), fake: g("fake") === "1", era: g("era") === "1", low: g("low") === "1" };
  }
  function archiveHref(a) {
    const p = new URLSearchParams();
    ["preset", "designer", "cat", "year", "disc", "profit", "maxp"].forEach((k) => { if (a[k]) p.set(k, a[k]); });
    if (a.sort && a.sort !== "profit") p.set("sort", a.sort);
    if (a.fake) p.set("fake", "1");
    if (a.era) p.set("era", "1");
    if (a.low) p.set("low", "1");
    const q = p.toString();
    return "#/archive" + (q ? "?" + q : "");
  }
  function archiveBody(a) {
    const b = { sort: a.sort, hide_fake: a.fake, require_era: a.era, allow_low: a.low };
    Object.entries(ARCH_KEYS).forEach(([k, v]) => { if (a[k] !== "" && a[k] != null && k !== "sort") b[v] = a[k]; });
    return b;
  }

  function archivePanel(a, apply) {
    const kb = META.kb;
    const opt = (v, n) => el("option", { value: v }, n);
    const sel = (opts, value, cb) => { const s = el("select", null, opts); s.value = value; s.addEventListener("change", () => cb(s.value)); return s; };
    const go = (patch) => apply(Object.assign({}, a, patch));
    const sections = [];
    const sec = (title, open, ...kids) => sections.push(el("details", { open: open || null }, el("summary", null, title), ...kids));
    const presets = META.presets;
    const dIds = [...new Set(presets.map((p) => p.designer).filter(Boolean))];
    sec("Дизайнер", true, sel([opt("", "Все дизайнеры"), ...dIds.map((id) => opt(id, (designerById(id) || { name: id }).name))], a.designer, (v) => go({ designer: v, preset: "" })),
      el("div", { class: "small muted" }, "Показаны дизайнеры, у которых есть архивные линии."));
    const lines = presets.filter((p) => !a.designer || p.designer === a.designer);
    sec("Линия / эпоха", true, sel([opt("", "Все линии (" + lines.length + ")"), ...lines.map((p) => opt(p.id, p.name))], a.preset, (v) => go({ preset: v })));
    const catOpts = [opt("", "Все категории")];
    kb.groups.forEach((g) => { catOpts.push(el("optgroup", { label: g.name }, g.cats.map((c) => opt(c.id, c.name)))); });
    sec("Категория", a.cat, sel(catOpts, a.cat, (v) => go({ cat: v })), el("div", { class: "small muted" }, "Категория добавляется в первый запрос линии и проверяется по названию."));
    const cur = a.preset ? presets.find((p) => p.id === a.preset) : null;
    const [y0, y1] = cur ? cur.years : [1990, 2018];
    const years = []; for (let y = y1; y >= y0; y--) years.push(y);
    sec("Год или сезон", a.year, sel([opt("", "Любой"), ...years.map((y) => opt(String(y), String(y)))], a.year, (v) => go({ year: v })),
      el("div", { class: "small muted" }, "Год берётся из названия лота (04AW, 2004, AW04)."));
    const num = (key, ph) => {
      const i = el("input", { type: "number", min: "0", placeholder: ph, value: a[key] });
      i.addEventListener("keydown", (e) => { if (e.key === "Enter") go({ [key]: i.value.trim() }); });
      i.addEventListener("change", () => go({ [key]: i.value.trim() }));
      return i;
    };
    sec("Условия находки", a.disc || a.profit || a.maxp,
      el("label", { class: "small muted" }, "Скидка к рынку не меньше, %"), num("disc", "по умолч. " + S.min_discount_pct),
      el("label", { class: "small muted" }, "Прибыль не меньше, ₽"), num("profit", "по умолч. " + S.min_profit_rub),
      el("label", { class: "small muted" }, "Цена лота не больше, ₽"), num("maxp", "без ограничения"));
    const chk = (key, text) => {
      const c = el("input", { type: "checkbox", checked: a[key] });
      c.addEventListener("change", () => go({ [key]: c.checked }));
      return el("label", { class: "chk" }, c, text);
    };
    sec("Надёжность", a.fake || a.era || a.low,
      chk("fake", "Скрыть подозрительно дешёвые (риск подделки)"),
      chk("era", "Только если эпоха указана в названии (год, сезон, имя дизайнера)"),
      chk("low", "Показывать и при низкой уверенности рыночной цены"));
    return el("aside", { class: "filters", id: "filters" }, ...sections,
      el("a", { class: "btn", style: "margin-top:14px", href: "#/archive" }, "Сбросить фильтры"));
  }

  async function viewArchive(rid, params) {
    const a = archiveFromParams(params || new URLSearchParams());
    const root = view(); root.replaceChildren();
    const apply = (na) => { location.hash = archiveHref(na); };
    const panel = archivePanel(a, apply);
    const cur = a.preset ? META.presets.find((p) => p.id === a.preset) : null;
    const dz = cur && cur.designer ? designerById(cur.designer) : (a.designer ? designerById(a.designer) : null);
    const sortS = el("select", null, ARCH_SORTS.map(([v, n]) => el("option", { value: v, selected: v === a.sort }, n)));
    sortS.addEventListener("change", () => apply(Object.assign({}, a, { sort: sortS.value })));
    const progress = el("div", { class: "small muted", style: "margin:6px 0 10px" });
    const results = el("div");
    const head = el("div", { class: "bar" }, el("h2", { style: "margin:0" }, "Архивные находки"),
      el("div", { class: "row" }, sortS, el("button", { class: "btn fbtn", onclick: () => panel.classList.toggle("open") }, "Фильтры")));
    const intro = el("div", null,
      el("p", { class: "muted", style: "margin:6px 0 10px;max-width:820px" },
        "Вещи коллекционных линий и эпох дизайнеров (" + META.presets.length + " линий: Dior Homme by Hedi Slimane, Helmut Lang, Number (N)ine, Raf Simons, Margiela, Saint Laurent, Celine by Phoebe Philo и др.), выставленные дешевле рынка. Рыночная цена — медиана проданных похожих лотов на Mercari. Сортировка действует внутри каждой подгруженной порции."),
      cur ? el("div", { class: "panel", style: "margin-bottom:10px" },
        el("b", null, cur.name), cur.fake_risk ? el("span", { class: "badge bad", style: "margin-left:8px" }, "⚠ много подделок") : null,
        el("div", { class: "small muted", style: "margin-top:4px" },
          dz ? ["Дизайнер: ", el("a", { href: href({ designer: dz.id, dbrand: cur.dbrand }) }, dz.name), " · эпоха линии: " + cur.years[0] + "–" + cur.years[1] + ". "] : "Эпоха линии: " + cur.years[0] + "–" + cur.years[1] + ". ",
          cur.note || "")) : null,
      el("div", { class: "warnbox" }, "Архивность определяется по названию лота (бренд + год/сезон, имя дизайнера или слова archive/vintage), а подлинность не проверяется: у многих из этих брендов много подделок. Перед покупкой смотрите фото бирок и фурнитуры и рейтинг продавца."));
    root.append(el("div", { class: "layout" }, panel, el("div", null, head, intro, progress, results)));
    let scanned = 0;
    infinite(results, (token) => api("/api/archive", Object.assign(archiveBody(a), { token })), rid, {
      cardOpts: () => ({ profit: true }),
      empty: "Ничего не подошло под условия. Смягчите скидку/прибыль, выберите другую линию или включите показ при низкой уверенности цены.",
      onData: (r) => {
        scanned += r.scanned || 0;
        const [i, n] = r.progress || [0, 0];
        progress.textContent = r.lines ? "Проверено запросов: " + i + " из " + n + " · линий: " + r.lines + " · просмотрено лотов: " + scanned +
          (r.errors && r.errors.length ? " · часть запросов не выполнена: " + r.errors[0] : "") : "Для этого сочетания нет архивных линий.";
      },
    });
  }

  // ------------------------------------------------------------------ главная: подборки + бесконечная лента
  function interestPicker(cold) {
    const pick = new Set();
    const chips = META.presets.map((p) => {
      const b = el("button", { type: "button", class: "chip" }, p.name);
      b.addEventListener("click", () => { if (pick.has(p.id)) { pick.delete(p.id); b.classList.remove("on"); } else { pick.add(p.id); b.classList.add("on"); } });
      return b;
    });
    const apply = el("button", { class: "btn primary", onclick: async () => {
      if (!pick.size) { toast("Отметьте хотя бы одну линию"); return; }
      pick.forEach((id) => track("interest", null, { preset: id }));
      await flushEvents(); route();
    } }, "Применить");
    return el("details", { class: "panel", open: cold },
      el("summary", null, cold ? "Выберите, что вам интересно" : "Добавить интересы"),
      el("p", { class: "small muted" }, "Отметьте архивные линии: лента подстроится сразу, а дальше учится на ваших просмотрах, избранном и поисках."),
      el("div", { class: "chips" }, chips), apply);
  }

  const HOME_TILES = ["hedi", "punk", "grunge", "dystopia", "margiela_martin", "phoebe", "avantgarde", "leather"];
  const coverQueue = [];
  let coverBusy = false;
  async function pumpCovers() {
    if (coverBusy) return;
    coverBusy = true;
    while (coverQueue.length) {
      const job = coverQueue.shift();
      if (job.rid !== renderId) continue;
      try { job.done(await api("/api/cover", { kind: job.kind, id: job.id })); } catch (e) { job.done(null); }
    }
    coverBusy = false;
  }
  function tile(kind, id, eyebrow, title, link, rid, lazy) {
    const cells = [0, 1, 2, 3].map(() => el("div", null, el("div", { class: "skel" })));
    const t = el("a", { class: "tile", href: link }, el("span", { class: "eyebrow" }, eyebrow), el("span", { class: "tt" }, title), el("div", { class: "mosaic" }, cells));
    const job = { kind, id, rid, done: (r) => {
      if (!t.isConnected) return;
      const items = (r && r.items) || [];
      cells.forEach((c, i) => {
        c.replaceChildren(items[i] ? img(items[i].thumb, items[i].name) : el("div", { class: "noimg" }, r ? "" : "—"));
        if (i === 3) c.append(el("div", { class: "more" }, "+ Смотреть ещё"));
      });
    } };
    if (lazy && "IntersectionObserver" in window) {
      const o = new IntersectionObserver((en) => { if (en.some((x) => x.isIntersecting)) { o.disconnect(); coverQueue.push(job); pumpCovers(); } }, { rootMargin: "200px" });
      observers.push(o); o.observe(t);
    } else coverQueue.push(job);
    return t;
  }


  // ------------------------------------------------------------------ все подборки
  const COLL_GROUPS = [["Эпохи и дизайнеры", ["hedi", "tomford", "raf", "margiela_martin", "phoebe", "kva", "mcqueen_lee", "ghesquiere", "y2k"]],
    ["Стили и сцены", ["punk", "grunge", "dystopia", "ura", "avantgarde", "tech", "workwear"]],
    ["Категории", ["leather", "bags", "denim", "footwear", "silver", "scarves", "knit", "outer"]], ["Женское", ["womens"]]];
  function viewCollections(rid) {
    const root = view(); root.replaceChildren(el("h2", null, "Все подборки"),
      el("p", { class: "muted", style: "margin-top:-6px;max-width:760px" }, "Подборки собираются по базе брендов и дизайнеров: ключевые слова, годы и бренды×категории. Обложки подгружаются по мере прокрутки."));
    const all = META.kb.collections, used = new Set();
    const groups = COLL_GROUPS.map(([title, ids]) => [title, ids.map((id) => all.find((c) => c.id === id)).filter(Boolean)]);
    groups.forEach(([, list]) => list.forEach((c) => used.add(c.id)));
    const rest = all.filter((c) => !used.has(c.id));
    if (rest.length) groups.push(["Прочее", rest]);
    groups.forEach(([title, list]) => {
      if (!list.length) return;
      root.append(el("div", { class: "sect-h coll-group" }, el("h3", null, title)));
      const tiles = el("div", { class: "tiles" });
      list.forEach((c) => tiles.append(tile("collection", c.id, c.label, c.title, href({ collection: c.id }), rid, true)));
      root.append(tiles);
    });
  }

  async function viewRecs(rid) {
    const root = view();
    root.replaceChildren();
    const kb = META.kb;
    // подборки
    root.append(el("div", { class: "sect-h", style: "margin-top:0" }, el("h3", null, "Подборки"), el("a", { href: "#/designers" }, "Все дизайнеры →")));
    const tiles = el("div", { class: "tiles" });
    HOME_TILES.map((id) => kb.collections.find((c) => c.id === id)).filter(Boolean).forEach((c) =>
      tiles.append(tile("collection", c.id, c.label, c.title, href({ collection: c.id }), rid)));
    root.append(tiles);
    root.append(el("div", { style: "margin-top:14px" }, el("a", { class: "btn", href: "#/collections" }, "Все подборки (" + kb.collections.length + ") →")));
    pumpCovers();
    // популярные бренды / дизайнеры
    root.append(el("div", { class: "sect-h" }, el("h3", null, "Популярные дизайнеры"), el("a", { href: "#/brands" }, "Все бренды →")),
      el("div", { class: "dlist" }, kb.brands.filter((b) => b.popular).map((b) => el("a", { href: href({ brand: b.id }) }, b.name))));
    // эпохи
    const eras = kb.designers.filter((d) => d.eras.some((e) => !e.founder)).slice(0, 8);
    root.append(el("div", { class: "sect-h" }, el("h3", null, "Эпохи дизайнеров"), el("a", { href: "#/designers" }, "Все периоды →")),
      el("div", { class: "dlist" }, eras.flatMap((d) => d.eras.filter((e) => !e.founder).slice(0, 1).map((e) =>
        el("a", { href: href({ designer: d.id, dbrand: e.brand_id }) }, d.name + " · " + e.brand + " " + yrs(e.from, e.to))))));
    // лента
    const head = el("div", { class: "sect-h" }, el("h3", null, "Лента для вас"),
      el("div", { class: "row" },
        el("button", { class: "btn", onclick: async () => {
          if (!confirm("Стереть историю интересов для рекомендаций? Избранное останется.")) return;
          await api("/api/recs/reset"); toast("История интересов стёрта"); route();
        } }, "Сбросить историю")));
    const meta = el("div"), host = el("div");
    root.append(head, meta, host);
    try { await flushEvents(); } catch (e) { /* не критично */ }
    infinite(host, (token, shown) => api("/api/feed", { token, seen: [...shown].slice(-600) }), rid, {
      empty: "Пока нечего показать. Выберите интересы выше или найдите что-нибудь через поиск.",
      cardOpts: (it) => ({ reason: it.reason, dismiss: true }),
      onData: (r, first) => {
        if (!first) return;
        meta.replaceChildren();
        if (r.interests && r.interests.length) meta.append(el("div", { class: "row", style: "margin:4px 0 12px" }, el("span", { class: "muted small" }, "Ваши интересы:"),
          r.interests.map((i) => el("span", { class: "badge info" }, i.label))));
        if (r.note) meta.append(el("div", { class: "warnbox" }, r.note));
        meta.append(interestPicker(r.cold));
      },
    });
  }

  // ------------------------------------------------------------------ аккаунт
  function viewAccount() {
    const root = view(); root.replaceChildren();
    const old = el("input", { type: "password", autocomplete: "current-password" }), nw = el("input", { type: "password", autocomplete: "new-password" });
    const del = el("input", { type: "password", autocomplete: "current-password", placeholder: "пароль для подтверждения" });
    const msg = el("div", { class: "small", style: "margin-top:8px" });
    root.append(el("h2", null, "Аккаунт"),
      el("div", { class: "panel" },
        el("p", { style: "margin-top:0" }, "Вы вошли как ", el("b", null, USER.username), ". Это аккаунт приложения (не Mercari): в нём хранятся избранное, настройки и история интересов для рекомендаций. С другого устройства войдите под тем же именем."),
        el("button", { class: "btn", onclick: logout }, "Выйти")),
      el("div", { class: "panel" }, el("h3", null, "Сменить пароль"),
        el("div", { class: "form" }, el("label", null, "Текущий пароль", old), el("label", null, "Новый пароль (минимум 8 символов)", nw)),
        el("button", { class: "btn primary", style: "margin-top:12px", onclick: async () => {
          try { await api("/api/auth/password", { old: old.value, new: nw.value }); USER = null; showAuth("Пароль изменён. Войдите снова."); }
          catch (e) { msg.className = "small neg"; msg.textContent = e.message; }
        } }, "Сменить"), msg),
      el("div", { class: "panel" }, el("h3", null, "Удалить аккаунт"),
        el("p", { class: "small muted" }, "Будут удалены избранное, настройки и история интересов на сервере."),
        el("div", { class: "row" }, del, el("button", { class: "btn", onclick: async () => {
          if (!confirm("Удалить аккаунт без возможности восстановления?")) return;
          try { await api("/api/auth/delete", { password: del.value }); USER = null; FAV = []; showAuth("Аккаунт удалён."); }
          catch (e) { toast(e.message); }
        } }, "Удалить аккаунт"))));
  }

  async function logout() {
    await flushEvents();
    try { await api("/api/auth/logout"); } catch (e) { /* уже вышли */ }
    USER = null; FAV = []; PRICES = {}; S = {}; trCache.clear();
    showAuth();
  }

  function showAuth(note) {
    USER = null; evQueue = [];
    document.body.classList.add("anon");
    $("#demo-banner").hidden = true;
    const root = view(); root.replaceChildren();
    let mode = "login";
    const name = el("input", { type: "text", autocomplete: "username", required: true, maxlength: "32" });
    const pass = el("input", { type: "password", autocomplete: "current-password", required: true });
    const err = el("div", { class: "small neg", style: "min-height:20px;margin-top:8px" });
    const title = el("h2", { style: "margin-top:0" }), submit = el("button", { class: "btn primary", type: "submit", style: "width:100%;margin-top:14px" });
    const toggle = el("a", { href: "javascript:void(0)", class: "small", style: "color:var(--info)" });
    const draw = () => {
      title.textContent = mode === "login" ? "Вход" : "Регистрация";
      submit.textContent = mode === "login" ? "Войти" : "Создать аккаунт";
      pass.autocomplete = mode === "login" ? "current-password" : "new-password";
      toggle.textContent = mode === "login" ? "Нет аккаунта? Зарегистрироваться" : "Уже есть аккаунт? Войти";
      toggle.hidden = mode === "login" && !REG_OPEN;
      err.textContent = "";
    };
    toggle.addEventListener("click", () => { mode = mode === "login" ? "register" : "login"; draw(); });
    const form = el("form", { class: "panel auth", novalidate: true }, title,
      note ? el("div", { class: "infobox" }, note) : null,
      el("label", { class: "small muted" }, "Имя", name), el("label", { class: "small muted", style: "display:block;margin-top:10px" }, "Пароль", pass),
      mode === "register" ? null : null, submit, err, el("div", { style: "margin-top:6px" }, toggle),
      el("p", { class: "small muted", style: "margin-bottom:0" }, "Это аккаунт приложения (не Mercari): в нём хранятся ваше избранное, настройки и история интересов для рекомендаций. Пароль от Mercari здесь вводить не нужно."));
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); submit.disabled = true; err.textContent = "";
      try {
        const r = await api(mode === "login" ? "/api/auth/login" : "/api/auth/register", { username: name.value.trim(), password: pass.value });
        await startApp(r.user);
      } catch (ex) { err.textContent = ex.message; } finally { submit.disabled = false; }
    });
    draw();
    root.append(form);
    name.focus();
  }

  // ------------------------------------------------------------------ настройки
  const FIELDS = [
    ["Расходы на выкуп и доставку", [
      ["proxy_fee_pct", "Комиссия посредника, %"], ["proxy_fee_jpy", "Комиссия посредника, ¥ за лот"],
      ["domestic_ship_jpy", "Доставка по Японии, ¥"], ["ship_rub_per_kg", "Доставка Япония → РФ, ₽ за кг (0 = автоматически по средним ставкам)"], ["ship_handling_rub", "Приёмка и перевозка по РФ, ₽ за посылку"],
      ["resale_fee_pct", "Комиссия площадки перепродажи, %"], ["resale_multiplier", "Коэффициент цены перепродажи в РФ к японской рыночной"],
      ["jpy_rub_manual", "Свой курс ¥→₽ (0 = курс ЦБ РФ)"]]],
    ["Архивные находки", [
      ["min_discount_pct", "Дешевле рынка не менее, %"], ["min_profit_rub", "Прибыль не менее, ₽"], ["archive_min_age_days", "Лот висит не менее, дней (0 = любой)"]]],
  ];
  function viewSettings() {
    const root = view(); root.replaceChildren();
    const draft = Object.assign({}, S);
    const field = (label, control, help) => el("label", null, label, control, help ? el("small", null, help) : null);
    const sel = (key, opts, disabled) => {
      const s = el("select", { disabled }, opts.map(([v, n]) => el("option", { value: v, selected: draft[key] === v }, n)));
      s.addEventListener("change", () => { draft[key] = s.value; if (key === "translate_provider") deeplBox.hidden = s.value !== "deepl"; });
      return s;
    };
    const num = (key) => { const i = el("input", { type: "number", min: "0", step: "any", value: draft[key] }); i.addEventListener("input", () => (draft[key] = i.value)); return i; };
    const deepl = el("input", { type: "password", value: draft.deepl_key || "", autocomplete: "off", placeholder: "ключ DeepL API" });
    deepl.addEventListener("input", () => (draft.deepl_key = deepl.value));
    const deeplBox = field("Ключ DeepL", deepl, "Хранится только в вашем браузере");
    deeplBox.hidden = draft.translate_provider !== "deepl";
    const forced = META.forced_mode;
    const arc = el("input", { type: "checkbox", checked: !!draft.archive_require_era });
    arc.addEventListener("change", () => (draft.archive_require_era = arc.checked));

    const form = el("div", { class: "form" },
      field("Режим данных", sel("mode", [["demo", "Демо (выдуманные лоты и заглушки вместо фото)"], ["live", "Живой Mercari Japan"]], !!forced), forced ? "Режим задан сервером: " + forced : "Для реальных лотов и фото выберите «Живой»"),
      field("Перевод названий и описаний", sel("translate_provider", [["off", "Выключен"], ["google", "Google Translate (рекомендуется, без ключа)"], ["glossary", "Офлайн-словарь (только бренды и базовые слова, остальное остаётся японским)"], ["mymemory", "MyMemory (без ключа, лимиты)"], ["deepl", "DeepL (нужен ключ)"], ["libretranslate", "LibreTranslate (если настроен на сервере)"]])),
      field("Язык перевода", sel("translate_target", [["ru", "Русский"], ["en", "English"]])),
      deeplBox);
    const groups = FIELDS.map(([title, fields]) => [el("h3", { style: "grid-column:1/-1;margin:10px 0 0" }, title), ...fields.map(([k, l]) => field(l, num(k)))]);
    form.append(...groups.flat(), el("label", { class: "cb", style: "grid-column:1/-1" }, arc, "В архивных находках требовать подтверждение эпохи в названии (год, сезон 04AW или имя дизайнера)"));

    const save = el("button", { class: "btn primary", onclick: async () => {
      const next = Object.assign({}, draft);
      for (const [, fields] of FIELDS) for (const [k] of fields) next[k] = Number(next[k]) >= 0 ? Number(next[k]) : META.defaults[k];
      next.min_discount_pct = Number(next.min_discount_pct); next.archive_min_age_days = Number(next.archive_min_age_days);
      S = next; persist();
      try { META = await api("/api/meta"); } catch (e) { /* оставляем прежние курсы */ }
      trCache.clear(); renderTabs(); drawChrome(); toast("Настройки сохранены");
    } }, "Сохранить");
    const reset = el("button", { class: "btn", onclick: () => { if (confirm("Сбросить настройки к значениям по умолчанию?")) { S = Object.assign({}, META.defaults); persist(); viewSettings(); drawChrome(); } } }, "Сбросить");
    root.append(el("h2", null, "Настройки"), form, el("div", { class: "row", style: "margin-top:18px" }, save, reset),
      el("p", { class: "small muted" }, "Настройки и избранное сохраняются в вашем аккаунте. Курс иены берётся у ЦБ РФ (обновляется каждые 6 часов)."));
  }

  // ------------------------------------------------------------------ каркас, главное меню и маршрутизация
  const LINKS = [["recs", "Главная"], ["fav", "Избранное"], ["archive", "Архив"], ["settings", "Настройки"], ["account", "Аккаунт"]];
  let currentTab = "recs", megaOpen = "", megaTimer = null;

  function megaContent(id) {
    const kb = META.kb;
    const col = (title, links, all) => el("div", null, el("h5", null, title), links, all ? el("a", { class: "all", href: all[1] }, all[0] + " →") : null);
    const catCol = (g, extra) => col(g.name, [g.cats.map((c) => el("a", { href: href({ cat: c.id }) }, c.name)), el("a", { class: "all", href: href({ group: g.id }) }, "Всё: " + g.name.toLowerCase() + " →")]);
    if (id === "designers") {
      const list = kb.brands.filter((b) => b.popular);
      const half = Math.ceil(list.length / 3);
      return [0, 1, 2].map((i) => col(i === 0 ? "Популярные дизайнеры" : " ", list.slice(i * half, (i + 1) * half).map((b) => el("a", { href: href({ brand: b.id }) }, b.name)),
        i === 2 ? ["Все бренды", "#/brands"] : null));
    }
    if (id === "eras") {
      const ds = kb.designers.filter((d) => d.eras.some((e) => !e.founder));
      return ds.map((d) => col(d.name, d.eras.filter((e) => !e.founder).map((e) => el("a", { href: href({ designer: d.id, dbrand: e.brand_id }) }, e.brand, el("small", null, yrs(e.from, e.to)))),
        ["Все вещи " + d.name, href({ designer: d.id })])).concat([col("Основатели-дизайнеры", kb.designers.filter((d) => d.eras.every((e) => e.founder)).map((d) => el("a", { href: href({ designer: d.id }) }, d.name)), ["Все дизайнеры", "#/designers"])]);
    }
    if (id === "clothes") return [kb.groups.find((g) => g.id === "outer"), kb.groups.find((g) => g.id === "top"), kb.groups.find((g) => g.id === "bottom")].filter(Boolean).map(catCol)
      .concat([col("Отдел", [el("a", { href: href({ dept: "m" }) }, "Мужское"), el("a", { href: href({ dept: "w" }) }, "Женское")])]);
    if (id === "shoes") return [catCol(kb.groups.find((g) => g.id === "shoes"))];
    if (id === "bags") return [kb.groups.find((g) => g.id === "bag"), kb.groups.find((g) => g.id === "acc")].filter(Boolean).map(catCol);
    if (id === "collections") {
      const per = Math.ceil(kb.collections.length / 4);
      return [0, 1, 2, 3].map((i) => col(i === 0 ? "Подборки" : " ", kb.collections.slice(i * per, (i + 1) * per).map((c) => el("a", { href: href({ collection: c.id }) }, c.title)),
        i === 3 ? ["Все подборки", "#/collections"] : null));
    }
    return [];
  }
  const MEGA = [["designers", "Дизайнеры"], ["eras", "Эпохи"], ["clothes", "Одежда"], ["shoes", "Обувь"], ["bags", "Сумки и аксессуары"], ["collections", "Подборки"]];
  function closeMega() {
    megaOpen = ""; clearTimeout(megaTimer);
    $("#mega").hidden = true; $("#scrim").hidden = true;
    document.querySelectorAll("#nav-in button").forEach((b) => b.classList.remove("open"));
  }
  function openMega(id) {
    clearTimeout(megaTimer);
    if (megaOpen === id) return;
    megaOpen = id;
    const m = $("#mega");
    m.replaceChildren(el("div", { class: "mega-in" }, megaContent(id)));
    m.hidden = false; $("#scrim").hidden = false;
    document.querySelectorAll("#nav-in button").forEach((b) => b.classList.toggle("open", b.dataset.id === id));
  }
  function buildNav() {
    const nav = $("#nav-in");
    nav.replaceChildren(
      el("a", { href: "#/recs", "data-id": "recs" }, "Главная"),
      ...MEGA.map(([id, name]) => {
        const b = el("button", { type: "button", "data-id": id }, name);
        b.addEventListener("click", () => (megaOpen === id ? closeMega() : openMega(id)));
        b.addEventListener("mouseenter", () => { if (window.matchMedia("(hover:hover)").matches) { clearTimeout(megaTimer); megaTimer = setTimeout(() => openMega(id), 120); } });
        return b;
      }),
      ...LINKS.slice(1).map(([id, name]) => el("a", { href: "#/" + id, "data-id": id }, name)));
    const navBox = $("#nav");
    navBox.addEventListener("mouseleave", () => { clearTimeout(megaTimer); megaTimer = setTimeout(closeMega, 250); });
    navBox.addEventListener("mouseenter", () => clearTimeout(megaTimer));
    $("#scrim").addEventListener("click", closeMega);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMega(); });
    $("#mega").addEventListener("click", (e) => { if (e.target.closest("a")) closeMega(); });
  }
  function renderTabs() {
    document.querySelectorAll("#nav-in a").forEach((a) => {
      const id = a.dataset.id;
      a.classList.toggle("on", currentTab === id);
      if (id === "fav") a.textContent = FAV.length ? "Избранное (" + FAV.length + ")" : "Избранное";
    });
  }
  function drawChrome() {
    const r = META.rates;
    $("#rate-pill").textContent = "1 ¥ = " + r.JPY.toFixed(3) + " ₽ · " + META.rate_source;
    $("#user-pill").textContent = USER ? "👤 " + USER.username : "";
    const b = $("#demo-banner");
    if (S.mode === "demo") {
      b.hidden = false;
      b.replaceChildren("ДЕМО-РЕЖИМ: лоты выдуманные, а вместо фото — цветные заглушки; ссылки на Mercari из демо-лотов не откроются. Для реальных данных и фото включите «Живой Mercari» в ", el("a", { href: "#/settings" }, "настройках"), ".");
    } else b.hidden = true;
  }
  function route() {
    const rid = ++renderId;
    trQueue = [];
    observers.forEach((o) => o.disconnect()); observers = [];
    coverQueue.length = 0;
    closeMega();
    const raw = location.hash.slice(1) || "/recs";
    const [path, qs] = raw.split("?");
    const parts = path.split("/").filter(Boolean);
    const name = parts[0] || "search";
    currentTab = LINKS.some((t) => t[0] === name) ? name : "";
    renderTabs();
    window.scrollTo(0, 0);
    const arg = parts[1] ? decodeURIComponent(parts[1]) : "";
    if (name === "item" && arg) return viewItem(arg, rid);
    if (name === "seller" && arg) return viewSeller(arg, rid);
    if (name === "fav") return viewFav();
    if (name === "archive") return viewArchive(rid, new URLSearchParams(qs || ""));
    if (name === "recs") return viewRecs(rid);
    if (name === "collections") return viewCollections(rid);
    if (name === "settings") return viewSettings();
    if (name === "account") return viewAccount();
    if (name === "designers") return viewDesigners();
    if (name === "brands") return viewBrands();
    if (name === "designer" && arg) { location.replace(href({ designer: arg, dbrand: new URLSearchParams(qs || "").get("dbrand") || "" })); return; }
    if (name === "brand" && arg) { location.replace(href({ brand: arg })); return; }
    if (name === "collection" && arg) { location.replace(href({ collection: arg })); return; }
    if (name !== "search") $("#search-input").value = "";
    if (name === "search") return viewSearch(new URLSearchParams(qs || ""), rid);
    return viewRecs(rid);
  }

  async function startApp(user) {
    USER = user;
    document.body.classList.remove("anon");
    let st;
    try { st = await api("/api/state"); } catch (e) { return; }
    S = st.settings || {};
    FAV = (st.favorites || []).map(normFav).filter(Boolean);
    PRICES = st.prices || {};
    if (st.empty) {  // перенос данных, сохранённых в браузере до появления аккаунтов
      const lf = (LS.get("mw_fav", []) || []).map(normFav).filter(Boolean), ls = LS.get("mw_settings", null), lp = LS.get("mw_prices", null);
      if (lf.length) FAV = lf;
      if (ls) S = ls;
      if (lp) PRICES = lp;
      if (lf.length || ls || lp) persist();
    }
    try { META = await api("/api/meta"); }
    catch (e) { view().replaceChildren(errorBox("не удалось загрузить данные: " + e.message, () => location.reload())); return; }
    S = Object.assign({}, META.defaults, S);
    if (META.forced_mode) S.mode = META.forced_mode;
    if (!chromeReady) {
      chromeReady = true;
      buildNav();
      $("#search-form").addEventListener("submit", (e) => {
        e.preventDefault();
        const cur = location.hash.startsWith("#/search") ? new URLSearchParams(location.hash.split("?")[1] || "") : new URLSearchParams();
        const q = $("#search-input").value.trim();
        if (q) cur.set("q", q); else cur.delete("q");
        location.hash = "#/search" + (cur.toString() ? "?" + cur.toString() : "");
      });
      window.addEventListener("hashchange", () => { if (USER) route(); });
    }
    drawChrome(); renderTabs();
    if (!location.hash || location.hash === "#/") location.hash = "#/recs"; else route();
  }

  async function boot() {
    PRICES = {};
    let me;
    try { me = await api("/api/auth/me"); }
    catch (e) { view().replaceChildren(errorBox("не удалось связаться с сервером: " + e.message, () => location.reload())); return; }
    REG_OPEN = me.registration;
    if (me.user) await startApp(me.user); else showAuth();
  }
  boot();
})();
