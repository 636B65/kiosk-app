let currentRoute = "customer";

function parseRoute() {
    const hash = location.hash.replace(/^#\/?/, "");
    if (hash.startsWith("admin")) {
        return { page: "admin", view: hash.split("/")[1] || "dashboard" };
    }
    return { page: "customer" };
}

async function handleRoute() {
    const route = parseRoute();
    const t0 = performance.now();
    if (route.page !== currentRoute) {
        Modal.close();
    }
    currentRoute = route.page;
    if (route.page === "admin") {
        Admin.view = route.view;
        await Admin.render();
    } else {
        await Kiosk.render();
    }
    Debug.recordRoute(route.page + (route.view ? "/" + route.view : ""), performance.now() - t0);
}

document.addEventListener("DOMContentLoaded", () => {
    Kiosk.init();
    Admin.init();
    Actions.init();
    Debug.init();
    AppInfo.init();
    handleRoute();
    window.addEventListener("hashchange", () => handleRoute());
});

const Store = {
    categories: [],
    products: [],
    settings: {},
    cart: JSON.parse(localStorage.getItem("kiosk_cart") || "[]"),
    activeCategory: null,

    saveCart() {
        localStorage.setItem("kiosk_cart", JSON.stringify(this.cart));
    },

    cartCount() {
        return this.cart.reduce((n, i) => n + i.quantity, 0);
    },

    cartTotal() {
        return this.cart.reduce((sum, i) => sum + i.price * i.quantity, 0);
    },

    async loadPublicData() {
        const [categories, products, settings] = await Promise.all([
            API.get("/categories"),
            API.get("/products"),
            API.get("/settings"),
        ]);
        this.categories = categories;
        this.products = products;
        this.settings = settings;
        this.syncCart();
    },

    // Prices (and specials) can change while items lie in the cart; the server
    // charges today's price, so the cart must show that one.
    syncCart() {
        for (const item of this.cart) {
            const product = this.products.find((p) => p.id === item.product_id);
            if (!product) continue;
            item.name = product.name;
            item.price = effectivePrice(product);
        }
        this.saveCart();
    },

    async refresh() {
        const [categories, products] = await Promise.all([
            API.get("/categories"),
            API.get("/products?active_only=false"),
        ]);
        this.categories = categories;
        this.products = products;
    },
};

const Toast = {
    show(message, type = "info") {
        let container = document.querySelector(".toast-container");
        if (!container) {
            container = document.createElement("div");
            container.className = "toast-container";
            document.body.appendChild(container);
        }
        const el = document.createElement("div");
        el.className = `toast ${type}`;
        el.textContent = message;
        container.appendChild(el);
        setTimeout(() => el.remove(), 3000);
    },
    success(msg) { this.show(msg, "success"); },
    error(msg) { this.show(msg, "error"); },
};

const Modal = {
    open(content) {
        this.close();
        const overlay = document.createElement("div");
        overlay.className = "modal-overlay";
        overlay.id = "modal-overlay";
        overlay.innerHTML = `<div class="modal">${content}</div>`;
        document.body.appendChild(overlay);
        overlay.addEventListener("mousedown", (e) => {
            if (e.target === overlay) overlay.remove();
        });
    },
    close() {
        const el = document.getElementById("modal-overlay");
        if (el) el.remove();
    },
    fill(content) {
        const el = document.querySelector("#modal-overlay .modal");
        if (el) el.innerHTML = content;
    },
};

// Release + commit footer. version.json is written at image build time
// (frontend/Dockerfile) and CHANGELOG.md is copied in from the repo root.
const AppInfo = {
    info: null,

    async init() {
        const el = document.getElementById("app-version");
        if (!el) return;
        try {
            const res = await fetch("version.json", { cache: "no-store" });
            if (!res.ok) return;
            const info = await res.json();
            this.info = info;
            const version = info.version || "dev";
            const commit = String(info.commit || "");
            el.textContent = `Kiosk ${/^\d/.test(version) ? "v" + version : version}` +
                (commit ? ` · commit ${commit.slice(0, 7)}` : "");
            if (commit) el.title = commit;
        } catch {
            // Keep the static "Kiosk dev" fallback.
        }
    },

    async openChangelog() {
        Modal.open(`<h2>Changelog</h2><p style="color:var(--muted);">Loading…</p>`);
        let body;
        try {
            const res = await fetch("CHANGELOG.md", { cache: "no-store" });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            body = renderMarkdown(await res.text());
        } catch (err) {
            body = `<p>Could not load the changelog (${esc(err.message)}).</p>`;
        }
        Modal.fill(`
            <div class="changelog">${body}</div>
            <div style="display:flex; justify-content:flex-end; margin-top:1rem;">
                <button class="btn btn-secondary" data-action="modal-close">Close</button>
            </div>
        `);
        document.querySelector("#modal-overlay .modal")?.classList.add("modal-wide");
    },
};

// Minimal Markdown -> HTML for CHANGELOG.md: headings, bullet lists (with
// wrapped continuation lines), paragraphs, `code`, **bold** and [links](url).
function renderMarkdown(md) {
    const inline = (s) => esc(s)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    const out = [];
    let list = null;
    let para = null;
    const flush = () => {
        if (para) out.push(`<p>${inline(para.join(" "))}</p>`);
        if (list) out.push(`<ul>${list.map((li) => `<li>${inline(li)}</li>`).join("")}</ul>`);
        para = null;
        list = null;
    };
    for (const raw of md.split(/\r?\n/)) {
        const line = raw.trimEnd();
        const heading = line.match(/^(#{1,4})\s+(.*)$/);
        const item = line.match(/^\s*[-*]\s+(.*)$/);
        if (!line.trim()) {
            flush();
        } else if (heading) {
            flush();
            const level = Math.min(heading[1].length + 1, 5);
            out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
        } else if (item) {
            if (para) flush();
            (list = list || []).push(item[1]);
        } else if (list) {
            list[list.length - 1] += " " + line.trim();
        } else {
            (para = para || []).push(line.trim());
        }
    }
    flush();
    return out.join("\n");
}

const SUPPORTED_CURRENCIES = {
    AED: "UAE Dirham",
    AUD: "Australian Dollar",
    BRL: "Brazilian Real",
    CAD: "Canadian Dollar",
    CHF: "Swiss Franc",
    CNY: "Chinese Yuan",
    DKK: "Danish Krone",
    EUR: "Euro",
    GBP: "British Pound",
    HKD: "Hong Kong Dollar",
    INR: "Indian Rupee",
    JPY: "Japanese Yen",
    KRW: "South Korean Won",
    MXN: "Mexican Peso",
    NOK: "Norwegian Krone",
    NZD: "New Zealand Dollar",
    PLN: "Polish Zloty",
    RUB: "Russian Ruble",
    SEK: "Swedish Krona",
    SGD: "Singapore Dollar",
    USD: "US Dollar",
    ZAR: "South African Rand",
};

const fmt = (n) => {
    const currency = Store.settings.currency || "EUR";
    const code = SUPPORTED_CURRENCIES[currency] ? currency : "EUR";
    return new Intl.NumberFormat("sv-SE", {
        style: "currency",
        currency: code,
        minimumFractionDigits: 2,
    }).format(n ?? 0);
};

// The backend decides whether a scheduled special runs today (special_active);
// older payloads without the field fall back to the plain flag.
const isSpecialActive = (p) =>
    !!p && p.is_weekly_special && p.special_price != null && p.special_active !== false;

const effectivePrice = (p) => (isSpecialActive(p) ? p.special_price : (p?.price || 0));

// "active" | "scheduled" | "ended" | null for a product's special.
function specialState(p) {
    if (!p || !p.is_weekly_special || p.special_price == null) return null;
    if (isSpecialActive(p)) return "active";
    const today = new Date().toISOString().slice(0, 10);
    return p.special_starts_on && today < p.special_starts_on ? "scheduled" : "ended";
}

const isLowStock = (p) => p.stock <= (p.low_stock_threshold ?? 5);

// How customers can pay: the admin's list (public setting `payment_methods`, JSON).
const PAY_TYPES = {
    bank: ["🏦", "Bank"],
    phone: ["📱", "Phone"],
    qr: ["▦", "QR code"],
    link: ["🔗", "Link"],
    text: ["📝", "Other"],
};

function parsePayMethods(raw) {
    try {
        const list = JSON.parse(raw || "[]");
        return Array.isArray(list) ? list.filter((m) => m && typeof m === "object") : [];
    } catch {
        return [];
    }
}

// Uploaded QR codes are served from the image folder (the demo keeps them as data URLs).
function payQrSrc(image) {
    if (typeof image === "string" && image.startsWith("data:image/")) return image;
    return `/api/images/${encodeURIComponent(image || "")}`;
}

function fmtBytes(bytes) {
    if (bytes == null) return "—";
    const units = ["B", "KB", "MB", "GB"];
    let value = bytes;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) {
        value /= 1024;
        unit += 1;
    }
    return `${value.toFixed(unit ? 1 : 0)} ${units[unit]}`;
}

function fmtDuration(seconds) {
    const d = Math.floor(seconds / 86400);
    const h = Math.floor((seconds % 86400) / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    if (d) return `${d}d ${h}h`;
    if (h) return `${h}h ${m}m`;
    return `${m}m`;
}

const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));

function confetti({ particleCount = 180, duration = 3500 } = {}) {
    const colors = ["#f59e0b", "#ef4444", "#3b82f6", "#10b981", "#8b5cf6", "#ec4899", "#facc15"];
    const canvas = document.createElement("canvas");
    canvas.className = "confetti-layer";
    canvas.style.position = "fixed";
    canvas.style.inset = "0";
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.style.pointerEvents = "none";
    canvas.style.zIndex = "9999";
    document.body.appendChild(canvas);

    const dpr = window.devicePixelRatio || 1;
    const width = window.innerWidth;
    const height = window.innerHeight;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);

    const particles = Array.from({ length: particleCount }, () => ({
        x: Math.random() * width,
        y: -20 - Math.random() * height * 0.4,
        size: 6 + Math.random() * 7,
        color: colors[Math.floor(Math.random() * colors.length)],
        vx: (Math.random() - 0.5) * 3,
        vy: 2 + Math.random() * 4,
        rot: Math.random() * Math.PI * 2,
        vr: (Math.random() - 0.5) * 0.3,
        round: Math.random() < 0.4,
    }));

    const started = performance.now();
    const gravity = 0.08;
    function frame(now) {
        ctx.clearRect(0, 0, width, height);
        const elapsed = now - started;
        const fade = elapsed > duration - 600 ? Math.max(0, (duration - elapsed) / 600) : 1;
        for (const p of particles) {
            p.vy += gravity;
            p.x += p.vx;
            p.y += p.vy;
            p.rot += p.vr;
            ctx.save();
            ctx.globalAlpha = fade;
            ctx.translate(p.x, p.y);
            ctx.rotate(p.rot);
            ctx.fillStyle = p.color;
            if (p.round) {
                ctx.beginPath();
                ctx.arc(0, 0, p.size / 2, 0, Math.PI * 2);
                ctx.fill();
            } else {
                ctx.fillRect(-p.size / 2, -p.size / 4, p.size, p.size / 2);
            }
            ctx.restore();
        }
        if (elapsed < duration) {
            requestAnimationFrame(frame);
        } else {
            canvas.remove();
        }
    }
    requestAnimationFrame(frame);
}

function sortShopProducts(products) {
    return [...products].sort((a, b) => {
        const aSpec = isSpecialActive(a) ? 0 : 1;
        const bSpec = isSpecialActive(b) ? 0 : 1;
        if (aSpec !== bSpec) return aSpec - bSpec;
        return a.name.localeCompare(b.name);
    });
}

function renderProductImage(product) {
    if (product.image_url) {
        return `<img src="${esc(product.image_url)}" alt="${esc(product.name)}">`;
    }
    return `<span>${esc(product.name.charAt(0).toUpperCase())}</span>`;
}

// The API serializes UTC timestamps without an offset; `new Date()` would read those
// as local time and show them hours off. Respect explicit offsets too.
// Due dates are calendar days (23:59:59): show those with plain `new Date()`.
function parseTime(value) {
    return new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : value + "Z");
}

function paymentDeadline(value) {
    return parseTime(value).getTime();
}

function monthKey(dateStr) {
    const d = parseTime(dateStr);
    if (isNaN(d)) return "";
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    return `${d.getFullYear()}-${mm}`;
}

function monthLabel(key) {
    const [y, m] = key.split("-");
    const nm = new Intl.DateTimeFormat("sv-SE", { month: "long" }).format(new Date(Number(y), Number(m) - 1, 1));
    const cap = nm.charAt(0).toUpperCase() + nm.slice(1);
    return `${cap} ${y}`;
}

// Cancelled orders are listed but were never bought.
const ordersTotal = (orders) =>
    orders.reduce((sum, o) => sum + (o.status === "cancelled" ? 0 : o.total), 0);

function groupOrdersByMonth(orders) {
    const groups = {};
    for (const o of orders) {
        const k = monthKey(o.created_at) || "unknown";
        (groups[k] = groups[k] || []).push(o);
    }
    return Object.keys(groups)
        .sort((a, b) => (a === "unknown" ? -1 : b === "unknown" ? 1 : b.localeCompare(a)))
        .map((k) => ({ key: k, label: monthLabel(k), orders: groups[k] }));
}

function renderCustomerStats(stats) {
    if (!stats) return "";
    const rows = [
        ["Orders", stats.orders],
        ["Paid / unpaid / cancelled", `${stats.paid_orders} / ${stats.pending_orders} / ${stats.cancelled_orders}`],
        ["Items bought", stats.items_bought],
        ["Most bought", stats.top_item ? `${esc(stats.top_item)} (${stats.top_item_qty})` : "—"],
        ["Total spent", fmt(stats.total_spent)],
        ["Total paid", fmt(stats.total_paid)],
        ["Last paid", stats.last_paid_at ? parseTime(stats.last_paid_at).toLocaleString() : "—"],
        ["Last payment", stats.last_paid_at ? fmt(stats.last_paid_amount) : "—"],
        ["Last order", stats.last_order_at ? parseTime(stats.last_order_at).toLocaleString() : "—"],
        ["Average order", fmt(stats.avg_order)],
        ["Orders / month", stats.avg_orders_per_month],
        ["Busiest day", esc(stats.busiest_day || "—")],
    ];
    const months = stats.orders_per_month || [];
    const weekdays = stats.orders_by_weekday || [];
    const maxDay = Math.max(...weekdays.map((d) => d.orders), 1);
    return `
        <h3 style="margin:1rem 0 0.5rem;">Stats</h3>
        <div class="customer-stats">
            ${rows.map(([label, val]) => `
                <div class="customer-stat">
                    <div class="customer-stat-label">${label}</div>
                    <div class="customer-stat-value">${val}</div>
                </div>
            `).join("")}
        </div>
        ${months.length ? `
            <div class="history-month-head" style="font-size:0.9rem;">Purchases by month</div>
            <div class="customer-stats" style="margin-bottom:1rem;">
                ${months.map((m) => `
                    <div class="customer-stat">
                        <div class="customer-stat-label">${esc(m.month)}</div>
                        <div class="customer-stat-value">${m.orders} order(s) · ${fmt(m.spent)}</div>
                    </div>
                `).join("")}
            </div>
        ` : ""}
        ${weekdays.length ? `
            <div class="history-month-head" style="font-size:0.9rem;">Purchases by weekday</div>
            <div style="margin:0.5rem 0 1rem; display:flex; flex-direction:column; gap:0.3rem;">
                ${weekdays.map((d) => `
                    <div style="display:flex; align-items:center; gap:0.5rem; font-size:0.85rem;">
                        <span style="width:3.5rem; color:var(--muted);">${esc(d.day)}</span>
                        <div style="flex:1; height:10px; background:var(--border); border-radius:5px; overflow:hidden;">
                            <div style="height:100%; width:${Math.max(6, (d.orders / maxDay) * 100)}%; background:var(--primary); border-radius:5px;"></div>
                        </div>
                        <span style="width:2.5rem; text-align:right; font-weight:600;">${d.orders}</span>
                    </div>
                `).join("")}
            </div>
        ` : ""}
    `;
}