let currentUser = null;
let cachedTransactions = [];

const CATEGORY_COLORS = {
    Food: "#10b981",
    Travel: "#06b6d4",
    Shopping: "#f43f5e",
    Utilities: "#f59e0b",
    Entertainment: "#8b5cf6",
    Other: "#94a3b8",
};

function currencySymbol() {
    return (currentUser && currentUser.currency) || "₹";
}

function money(val) {
    return `${currencySymbol()}${Number(val || 0).toFixed(2)}`;
}

function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function currentMonthValue() {
    const input = document.getElementById("globalMonth");
    if (input && input.value) return input.value;
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}

async function apiFetch(url, options = {}) {
    const opts = { ...options };
    if (opts.body && !(opts.body instanceof FormData) && !opts.headers) {
        opts.headers = { "Content-Type": "application/json" };
    }
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        const err = new Error(data.message || `Request failed (${res.status})`);
        err.status = res.status;
        throw err;
    }
    return data;
}

// =========================================================
// AUTHENTICATION & NAVIGATION
// =========================================================

function switchAuthMode(mode) {
    const isLogin = mode === "login";
    document.getElementById("loginForm").classList.toggle("hidden", !isLogin);
    document.getElementById("registerForm").classList.toggle("hidden", isLogin);
    document.getElementById("tabLoginBtn").classList.toggle("active", isLogin);
    document.getElementById("tabRegisterBtn").classList.toggle("active", !isLogin);
}

function switchTab(tabName) {
    document.querySelectorAll(".tab-panel").forEach(el => el.classList.add("hidden"));
    document.querySelectorAll(".nav-btn").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.tab === tabName);
    });
    const target = document.getElementById(`tab-${tabName}`);
    if (target) target.classList.remove("hidden");
}

function showLoggedInUI(user) {
    currentUser = user;
    document.getElementById("authSection").classList.add("hidden");
    document.getElementById("appSection").classList.remove("hidden");
    document.getElementById("topbarControls").classList.remove("hidden");
    document.getElementById("userBadge").textContent = user.full_name || user.username;

    // Populate profile form
    document.getElementById("profFullName").value = user.full_name || "";
    document.getElementById("profEmail").value = user.email || "";
    document.getElementById("profIncome").value = user.monthly_income || 0;
    document.getElementById("profSavings").value = user.savings_goal || 0;
    document.getElementById("profCurrency").value = user.currency || "₹";

    refreshAll();
}

function showLoggedOutUI() {
    currentUser = null;
    document.getElementById("authSection").classList.remove("hidden");
    document.getElementById("appSection").classList.add("hidden");
    document.getElementById("topbarControls").classList.add("hidden");
}

document.getElementById("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("loginMsg");
    msg.textContent = "";
    try {
        const res = await apiFetch("/api/login", {
            method: "POST",
            body: JSON.stringify({
                username: document.getElementById("loginIdentifier").value.trim(),
                password: document.getElementById("loginPassword").value,
            }),
        });
        showLoggedInUI(res.user);
    } catch (err) {
        msg.style.color = "var(--danger)";
        msg.textContent = err.message;
    }
});

document.getElementById("registerForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("registerMsg");
    msg.textContent = "";
    try {
        const res = await apiFetch("/api/register", {
            method: "POST",
            body: JSON.stringify({
                username: document.getElementById("regUsername").value.trim(),
                full_name: document.getElementById("regFullName").value.trim(),
                email: document.getElementById("regEmail").value.trim(),
                monthly_income: Number(document.getElementById("regIncome").value || 0),
                savings_goal: Number(document.getElementById("regSavings").value || 0),
                password: document.getElementById("regPassword").value,
            }),
        });
        showLoggedInUI(res.user);
    } catch (err) {
        msg.style.color = "var(--danger)";
        msg.textContent = err.message;
    }
});

async function logoutUser() {
    await apiFetch("/api/logout", { method: "POST" });
    showLoggedOutUI();
}

async function loadDemoData() {
    try {
        const res = await apiFetch("/api/demo-seed", { method: "POST" });
        alert(res.message);
        refreshAll();
    } catch (err) {
        alert(err.message);
    }
}

// =========================================================
// DASHBOARD & SVG CHARTS
// =========================================================

async function loadDashboard() {
    const month = currentMonthValue();
    const data = await apiFetch(`/api/dashboard?month=${encodeURIComponent(month)}`);
    currentUser = data.user;

    const summary = data.summary;
    const comp = data.budget_comparison;
    const overall = comp.overall;
    const subSav = data.subscription_savings;

    // KPI cards
    document.getElementById("kpiSpent").textContent = money(summary.total_spent);
    const momPrefix = summary.mom_change >= 0 ? "+" : "";
    document.getElementById("kpiMom").textContent = `${momPrefix}${summary.mom_change_pct}% vs ${summary.previous_month}`;

    if (overall.limit > 0) {
        document.getElementById("kpiRemaining").textContent = money(overall.remaining);
        document.getElementById("kpiBudgetPct").textContent = `${overall.utilization_pct}% of ${money(overall.limit)} used`;
    } else {
        document.getElementById("kpiRemaining").textContent = "No Limit";
        document.getElementById("kpiBudgetPct").textContent = "Set a monthly budget";
    }

    document.getElementById("kpiSubsCost").textContent = money(subSav.total_monthly_cost);
    document.getElementById("kpiSubsCount").textContent = `${subSav.active_count} active / month`;

    document.getElementById("kpiSavings").textContent = money(subSav.potential_monthly_savings);
    document.getElementById("kpiSavingsAnnual").textContent = `${money(subSav.potential_annual_savings)} / year`;

    document.getElementById("summaryMonthBadge").textContent = month;

    renderDonutChart(summary.categories);
    renderBudgetBarChart(comp.categories);
    renderTrendChart(summary.monthly_trend);
    renderMonthlySummary(summary);
    renderAnomalies(data.anomalies);
    renderPrediction(data.prediction);
    renderBudgetComparison(comp);
    renderBudgetInputs(data.budget_comparison);
    renderAlerts(data.alerts, data.unread_alerts);
    renderSubscriptions(data.subscriptions, subSav);
}

function renderDonutChart(categories) {
    const container = document.getElementById("categoryDonutChart");
    const nonZero = categories.filter(c => c.amount > 0);
    if (nonZero.length === 0) {
        container.innerHTML = '<div class="empty-state">No expenses recorded for this month.</div>';
        return;
    }

    const total = nonZero.reduce((acc, c) => acc + c.amount, 0);
    const radius = 68;
    const cx = 90;
    const cy = 90;
    const circumference = 2 * Math.PI * radius;
    let offset = 0;

    const circles = nonZero.map(cat => {
        const frac = cat.amount / total;
        const dash = frac * circumference;
        const color = CATEGORY_COLORS[cat.name] || CATEGORY_COLORS.Other;
        const segment = `<circle cx="${cx}" cy="${cy}" r="${radius}" fill="transparent" stroke="${color}" stroke-width="24" stroke-dasharray="${dash} ${circumference - dash}" stroke-dashoffset="${-offset}" transform="rotate(-90 ${cx} ${cy})" />`;
        offset += dash;
        return segment;
    }).join("");

    const legend = nonZero.map(cat => {
        const color = CATEGORY_COLORS[cat.name] || CATEGORY_COLORS.Other;
        return `
            <div class="legend-row">
                <span><span class="legend-dot" style="background:${color};"></span>${escapeHtml(cat.name)}</span>
                <strong>${money(cat.amount)} (${cat.percentage}%)</strong>
            </div>
        `;
    }).join("");

    container.innerHTML = `
        <svg width="180" height="180" viewBox="0 0 180 180" aria-label="Category spending donut chart">
            <circle cx="${cx}" cy="${cy}" r="${radius}" fill="transparent" stroke="var(--border)" stroke-width="24" />
            ${circles}
            <text x="${cx}" y="${cy - 4}" text-anchor="middle" font-size="11" fill="var(--text-muted)">TOTAL</text>
            <text x="${cx}" y="${cy + 14}" text-anchor="middle" font-size="14" font-weight="700" fill="var(--text)">${escapeHtml(money(total))}</text>
        </svg>
        <div class="legend-list">${legend}</div>
    `;
}

function renderBudgetBarChart(catComparisons) {
    const container = document.getElementById("budgetBarChart");
    const items = catComparisons.filter(c => c.limit > 0 || c.actual > 0);
    if (items.length === 0) {
        container.innerHTML = '<div class="empty-state">Set budgets or add transactions to compare limits vs actual spend.</div>';
        return;
    }

    const maxVal = Math.max(...items.map(c => Math.max(c.limit, c.actual)), 1);
    const width = 420;
    const height = 210;
    const padL = 38;
    const padB = 34;
    const chartW = width - padL - 14;
    const chartH = height - padB - 20;
    const groupW = chartW / items.length;
    const barW = Math.min(20, groupW * 0.32);

    const bars = items.map((c, idx) => {
        const gx = padL + idx * groupW + groupW / 2;
        const limitH = (c.limit / maxVal) * chartH;
        const actualH = (c.actual / maxVal) * chartH;
        const actualColor = c.status === "exceeded" ? "#ef4444" : (c.status === "near_limit" ? "#f59e0b" : "#10b981");
        return `
            <rect x="${gx - barW - 2}" y="${20 + chartH - limitH}" width="${barW}" height="${limitH}" rx="3" fill="#64748b" opacity="0.45"></rect>
            <rect x="${gx + 2}" y="${20 + chartH - actualH}" width="${barW}" height="${actualH}" rx="3" fill="${actualColor}"></rect>
            <text x="${gx}" y="${height - 12}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${escapeHtml(c.category.slice(0, 7))}</text>
        `;
    }).join("");

    container.innerHTML = `
        <div style="width:100%;">
            <svg viewBox="0 0 ${width} ${height}" style="width:100%;max-height:220px;">
                <line x1="${padL}" y1="${20 + chartH}" x2="${width - 10}" y2="${20 + chartH}" stroke="var(--border)" />
                ${bars}
            </svg>
            <div style="display:flex;justify-content:center;gap:16px;font-size:12px;color:var(--text-muted);">
                <span><span class="legend-dot" style="background:#64748b;"></span>Budget Limit</span>
                <span><span class="legend-dot" style="background:#10b981;"></span>Actual (OK)</span>
                <span><span class="legend-dot" style="background:#ef4444;"></span>Exceeded</span>
            </div>
        </div>
    `;
}

function renderTrendChart(trend) {
    const container = document.getElementById("trendChart");
    if (!trend || trend.every(t => t.total === 0)) {
        container.innerHTML = '<div class="empty-state">Add transactions across months to visualize your spending trend.</div>';
        return;
    }

    const maxVal = Math.max(...trend.map(t => t.total), 1);
    const w = 420;
    const h = 200;
    const padL = 24;
    const padB = 30;
    const chartW = w - padL * 2;
    const chartH = h - padB - 24;
    const stepX = trend.length > 1 ? chartW / (trend.length - 1) : chartW;

    const points = trend.map((pt, i) => {
        const x = padL + i * stepX;
        const y = 20 + chartH - (pt.total / maxVal) * chartH;
        return { x, y, ...pt };
    });

    const polyline = points.map(p => `${p.x},${p.y}`).join(" ");
    const baseY = 20 + chartH;
    const areaPoints = `${points[0].x},${baseY} ${polyline} ${points[points.length - 1].x},${baseY}`;
    const dots = points.map(p => `
        <circle cx="${p.x}" cy="${p.y}" r="4.5" fill="#10b981" stroke="#0f172a" stroke-width="2" />
        <text x="${p.x}" y="${p.y - 9}" text-anchor="middle" font-size="10" fill="var(--text)" font-weight="600">${Math.round(p.total)}</text>
        <text x="${p.x}" y="${h - 8}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${escapeHtml(p.month.slice(2))}</text>
    `).join("");

    container.innerHTML = `
        <svg viewBox="0 0 ${w} ${h}" style="width:100%;max-height:210px;">
            <defs>
                <linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="#10b981" stop-opacity="0.35" />
                    <stop offset="100%" stop-color="#10b981" stop-opacity="0.0" />
                </linearGradient>
            </defs>
            <line x1="${padL}" y1="${baseY}" x2="${w - padL}" y2="${baseY}" stroke="var(--border)" />
            <polygon fill="url(#trendGrad)" points="${areaPoints}" />
            <polyline fill="none" stroke="#10b981" stroke-width="3" points="${polyline}" />
            ${dots}
        </svg>
    `;
}

function renderMonthlySummary(summary) {
    const box = document.getElementById("monthlySummaryBox");
    const highTx = summary.highest_transaction
        ? `${money(summary.highest_transaction.amount)} (${escapeHtml(summary.highest_transaction.description || summary.highest_transaction.category)})`
        : "None";

    box.innerHTML = `
        <div class="summary-metrics">
            <div class="metric-box"><small>Transactions</small><strong>${summary.transaction_count}</strong></div>
            <div class="metric-box"><small>Avg Transaction</small><strong>${money(summary.average_transaction)}</strong></div>
            <div class="metric-box"><small>Recurring Spend</small><strong>${money(summary.recurring_transaction_spend)}</strong></div>
            <div class="metric-box"><small>One-Time Spend</small><strong>${money(summary.one_time_spend)}</strong></div>
        </div>
        <div style="margin-top:12px;font-size:13px;"><strong>Highest Expense:</strong> ${highTx}</div>
        <div class="list-item warning" style="margin-top:12px;">
            <div><strong>💡 Insight:</strong> ${escapeHtml(summary.insight)}</div>
        </div>
    `;
}

function renderAnomalies(anomalies) {
    const badge = document.getElementById("anomalyCountBadge");
    const list = document.getElementById("anomaliesList");
    badge.textContent = `${anomalies.length} detected`;
    badge.className = `pill ${anomalies.length > 0 ? "pill-danger" : "pill-safe"}`;

    if (anomalies.length === 0) {
        list.innerHTML = '<div class="empty-state">No unusual spending patterns detected for this month.</div>';
        return;
    }

    list.innerHTML = anomalies.map(a => `
        <div class="list-item ${a.severity === "high" ? "danger" : "warning"}">
            <div>
                <div style="display:flex;align-items:center;gap:8px;">
                    <strong>${escapeHtml(a.title)}</strong>
                    <span class="pill pill-${a.severity === "high" ? "danger" : "warning"}">${escapeHtml(a.severity.toUpperCase())}</span>
                </div>
                <div style="font-size:13px;margin-top:4px;">${escapeHtml(a.description)}</div>
            </div>
        </div>
    `).join("");
}

function renderPrediction(pred) {
    const box = document.getElementById("predictionBox");
    const statusClass = pred.status === "danger" ? "danger" : (pred.status === "safe" ? "safe" : "warning");
    box.innerHTML = `
        <div class="summary-metrics" style="margin-bottom:10px;">
            <div class="metric-box"><small>Avg Daily Spend</small><strong>${money(pred.average_daily)}</strong></div>
            <div class="metric-box"><small>Projected Month-End</small><strong>${money(pred.predicted_spending)}</strong></div>
        </div>
        <div class="list-item ${statusClass}">
            <div style="font-size:13px;"><strong>Forecast:</strong> ${escapeHtml(pred.recommendation)}</div>
        </div>
    `;
}

document.getElementById("affordForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = document.getElementById("affordResult");
    try {
        const res = await apiFetch("/api/afford", {
            method: "POST",
            body: JSON.stringify({
                amount: Number(document.getElementById("affordAmount").value),
                month: currentMonthValue(),
            }),
        });
        out.innerHTML = `<div class="list-item ${escapeHtml(res.status)}"><div><strong>${escapeHtml(res.message)}</strong></div></div>`;
    } catch (err) {
        out.innerHTML = `<div class="list-item danger"><div>${escapeHtml(err.message)}</div></div>`;
    }
});

// =========================================================
// TRANSACTIONS & CSV UPLOAD
// =========================================================

async function suggestTxCategory() {
    const desc = document.getElementById("txDescription").value.trim();
    const msg = document.getElementById("txFormMsg");
    if (!desc) {
        msg.style.color = "var(--warning)";
        msg.textContent = "Enter a description first to get a category suggestion.";
        return;
    }
    const res = await apiFetch("/api/categorize", {
        method: "POST",
        body: JSON.stringify({ description: desc }),
    });
    document.getElementById("txCategory").value = res.category;
    msg.style.color = "var(--primary)";
    msg.textContent = `Suggested category: ${res.category} (${res.confidence}% confidence)`;
}

document.getElementById("txForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("txFormMsg");
    msg.textContent = "";
    try {
        const res = await apiFetch("/api/transactions", {
            method: "POST",
            body: JSON.stringify({
                amount: Number(document.getElementById("txAmount").value),
                date: document.getElementById("txDate").value || undefined,
                description: document.getElementById("txDescription").value.trim(),
                category: document.getElementById("txCategory").value,
                payment_method: document.getElementById("txMethod").value,
                is_recurring: document.getElementById("txRecurring").checked,
            }),
        });
        document.getElementById("txForm").reset();
        document.getElementById("txCategory").value = "Auto";
        msg.style.color = "var(--success)";
        msg.textContent = `Saved under ${res.transaction.category}.`;
        await refreshAll();
    } catch (err) {
        msg.style.color = "var(--danger)";
        msg.textContent = err.message;
    }
});

document.getElementById("csvUploadForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("csvMsg");
    const fileInput = document.getElementById("csvFile");
    if (!fileInput.files.length) return;

    const formData = new FormData();
    formData.append("file", fileInput.files[0]);

    try {
        const res = await apiFetch("/api/transactions/upload", {
            method: "POST",
            body: formData,
        });
        msg.style.color = "var(--success)";
        msg.textContent = res.message;
        document.getElementById("csvUploadForm").reset();
        await refreshAll();
    } catch (err) {
        msg.style.color = "var(--danger)";
        msg.textContent = err.message;
    }
});

async function loadTransactions() {
    const month = currentMonthValue();
    const cat = document.getElementById("filterCategory").value;
    const search = document.getElementById("filterSearch").value.trim();

    const params = new URLSearchParams({ month });
    if (cat && cat !== "All") params.set("category", cat);
    if (search) params.set("search", search);

    const res = await apiFetch(`/api/transactions?${params.toString()}`);
    cachedTransactions = res.transactions;
    const tbody = document.getElementById("txTableBody");

    if (cachedTransactions.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="empty-state">No transactions found for the selected filter.</td></tr>';
        return;
    }

    tbody.innerHTML = cachedTransactions.map(tx => `
        <tr>
            <td>${escapeHtml(String(tx.date).slice(0, 10))}</td>
            <td>
                <strong>${escapeHtml(tx.description || tx.merchant || "Expense")}</strong>
                ${tx.is_recurring ? '<span class="pill pill-info" style="margin-left:6px;">Recurring</span>' : ""}
            </td>
            <td><span class="pill pill-info">${escapeHtml(tx.category)}</span></td>
            <td>${escapeHtml(tx.payment_method || "UPI")}</td>
            <td><strong>${money(tx.amount)}</strong></td>
            <td>
                <div class="btn-row" style="margin:0;">
                    <button type="button" class="btn btn-secondary btn-sm" onclick="openEditTxModal(${tx.id})">Edit</button>
                    <button type="button" class="btn btn-danger btn-sm" onclick="deleteTransaction(${tx.id})">Delete</button>
                </div>
            </td>
        </tr>
    `).join("");
}

function openEditTxModal(id) {
    const tx = cachedTransactions.find(t => t.id === id);
    if (!tx) return;
    document.getElementById("editTxId").value = tx.id;
    document.getElementById("editTxAmount").value = tx.amount;
    document.getElementById("editTxDesc").value = tx.description || "";
    document.getElementById("editTxCat").value = tx.category;
    document.getElementById("editTxDate").value = String(tx.date).slice(0, 10);
    document.getElementById("editTxModal").classList.remove("hidden");
}

function closeEditTxModal() {
    document.getElementById("editTxModal").classList.add("hidden");
}

document.getElementById("editTxForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("editTxId").value;
    await apiFetch(`/api/transactions/${id}`, {
        method: "PUT",
        body: JSON.stringify({
            amount: Number(document.getElementById("editTxAmount").value),
            description: document.getElementById("editTxDesc").value.trim(),
            category: document.getElementById("editTxCat").value,
            date: document.getElementById("editTxDate").value,
        }),
    });
    closeEditTxModal();
    await refreshAll();
});

async function deleteTransaction(id) {
    if (!confirm("Delete this transaction?")) return;
    await apiFetch(`/api/transactions/${id}`, { method: "DELETE" });
    await refreshAll();
}

// =========================================================
// BUDGETS & ALERTS
// =========================================================

function renderBudgetInputs(comp) {
    document.getElementById("budgetAll").value = comp.overall.limit || "";
    const map = {};
    comp.categories.forEach(c => { map[c.category] = c.limit || ""; });
    document.getElementById("budgetFood").value = map.Food || "";
    document.getElementById("budgetTravel").value = map.Travel || "";
    document.getElementById("budgetShopping").value = map.Shopping || "";
    document.getElementById("budgetUtilities").value = map.Utilities || "";
    document.getElementById("budgetEntertainment").value = map.Entertainment || "";
}

function renderBudgetComparison(comp) {
    const tbody = document.getElementById("budgetComparisonBody");
    const rows = [comp.overall, ...comp.categories];
    const statusLabel = {
        under_budget: "Under Budget",
        near_limit: "Near Limit",
        exceeded: "Exceeded",
        no_limit: "No Limit",
    };

    tbody.innerHTML = rows.map(row => {
        const name = row.category === "ALL" ? "Overall Monthly Budget" : row.category;
        const pctWidth = Math.min(row.utilization_pct, 100);
        const varianceText = row.limit > 0
            ? (row.remaining >= 0 ? `${money(row.remaining)} left` : `Over by ${money(Math.abs(row.remaining))}`)
            : "—";
        return `
            <tr>
                <td><strong>${escapeHtml(name)}</strong></td>
                <td>${row.limit > 0 ? money(row.limit) : "Not set"}</td>
                <td>${money(row.actual)}</td>
                <td>${varianceText}</td>
                <td style="min-width:140px;">
                    <div>${row.limit > 0 ? `${row.utilization_pct}%` : "—"}</div>
                    <div class="progress-track">
                        <div class="progress-fill ${escapeHtml(row.status)}" style="width:${pctWidth}%;"></div>
                    </div>
                </td>
                <td><span class="pill pill-${escapeHtml(row.status)}">${statusLabel[row.status] || row.status}</span></td>
            </tr>
        `;
    }).join("");
}

document.getElementById("budgetsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("budgetsMsg");
    msg.textContent = "";
    const budgets = {
        ALL: Number(document.getElementById("budgetAll").value || 0),
        Food: Number(document.getElementById("budgetFood").value || 0),
        Travel: Number(document.getElementById("budgetTravel").value || 0),
        Shopping: Number(document.getElementById("budgetShopping").value || 0),
        Utilities: Number(document.getElementById("budgetUtilities").value || 0),
        Entertainment: Number(document.getElementById("budgetEntertainment").value || 0),
    };
    try {
        const res = await apiFetch("/api/budgets", {
            method: "POST",
            body: JSON.stringify({ budgets, month: "ALL" }),
        });
        msg.style.color = "var(--success)";
        msg.textContent = res.message;
        await refreshAll();
    } catch (err) {
        msg.style.color = "var(--danger)";
        msg.textContent = err.message;
    }
});

function renderAlerts(alerts, unreadCount) {
    const badge = document.getElementById("alertCountBadge");
    badge.textContent = unreadCount;
    badge.classList.toggle("hidden", unreadCount === 0);

    const banner = document.getElementById("topAlertBanner");
    const activeDanger = alerts.find(a => !a.is_read && a.severity === "danger") || alerts.find(a => !a.is_read);
    if (activeDanger) {
        banner.className = `alert-banner ${activeDanger.severity === "danger" ? "danger" : "warning"}`;
        document.getElementById("topAlertText").textContent = `${activeDanger.title}: ${activeDanger.message}`;
    } else {
        banner.className = "alert-banner hidden";
    }

    const list = document.getElementById("alertsList");
    if (!alerts.length) {
        list.innerHTML = '<div class="empty-state">No alerts triggered. You are within your limits!</div>';
        return;
    }

    list.innerHTML = alerts.map(a => `
        <div class="list-item ${a.severity === "danger" ? "danger" : "warning"}" style="opacity:${a.is_read ? 0.65 : 1};">
            <div style="flex:1;">
                <strong>${escapeHtml(a.title)}</strong>
                <div style="font-size:13px;margin-top:4px;">${escapeHtml(a.message)}</div>
                <small style="color:var(--text-muted);">${escapeHtml(a.created_at)}</small>
            </div>
            ${a.is_read ? '<span class="pill pill-info">Read</span>' : `<button type="button" class="btn btn-secondary btn-sm" onclick="markAlertRead(${a.id})">Mark Read</button>`}
        </div>
    `).join("");
}

async function markAlertRead(id) {
    await apiFetch(`/api/alerts/${id}/read`, { method: "POST" });
    await loadDashboard();
}

async function markAllAlertsRead() {
    await apiFetch("/api/alerts/read-all", { method: "POST" });
    await loadDashboard();
}

// =========================================================
// SUBSCRIPTIONS & SAVINGS RECOMMENDATIONS
// =========================================================

document.getElementById("subForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("subMsg");
    msg.textContent = "";
    try {
        const res = await apiFetch("/api/subscriptions", {
            method: "POST",
            body: JSON.stringify({
                name: document.getElementById("subName").value.trim(),
                amount: Number(document.getElementById("subAmount").value),
                billing_cycle: document.getElementById("subCycle").value,
                category: document.getElementById("subCategory").value,
                usage_frequency: document.getElementById("subUsage").value,
                last_used_date: document.getElementById("subLastUsed").value || undefined,
            }),
        });
        document.getElementById("subForm").reset();
        msg.style.color = "var(--success)";
        msg.textContent = res.message;
        await refreshAll();
    } catch (err) {
        msg.style.color = "var(--danger)";
        msg.textContent = err.message;
    }
});

async function detectSubscriptions() {
    const res = await apiFetch("/api/subscriptions/detect", {
        method: "POST",
        body: JSON.stringify({ auto_add: true }),
    });
    alert(res.message);
    await refreshAll();
}

function renderSubscriptions(subs, subSav) {
    document.getElementById("savingsSummaryPill").textContent =
        `Potential Savings: ${money(subSav.potential_monthly_savings)}/mo (${money(subSav.potential_annual_savings)}/yr)`;

    const recList = document.getElementById("subRecommendationsList");
    if (!subSav.recommendations.length) {
        recList.innerHTML = '<div class="empty-state">No unnecessary subscription waste detected right now.</div>';
    } else {
        recList.innerHTML = subSav.recommendations.map(r => `
            <div class="list-item ${r.priority === "high" ? "danger" : (r.priority === "medium" ? "warning" : "safe")}">
                <div style="flex:1;">
                    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                        <strong>${escapeHtml(r.action)}: ${escapeHtml(r.subscription_name)}</strong>
                        <span class="pill pill-safe">Save ${money(r.monthly_savings)}/mo</span>
                    </div>
                    <div style="font-size:13px;margin-top:4px;">${escapeHtml(r.reason)}</div>
                </div>
                ${r.subscription_id ? `<button type="button" class="btn btn-danger btn-sm" onclick="updateSubStatus(${r.subscription_id}, 'cancelled')">Cancel</button>` : ""}
            </div>
        `).join("");
    }

    const subList = document.getElementById("subscriptionsList");
    if (!subs.length) {
        subList.innerHTML = '<div class="empty-state">No subscriptions tracked yet. Add one above or click Auto-Detect!</div>';
        return;
    }

    subList.innerHTML = subs.map(s => `
        <div class="list-item">
            <div>
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                    <strong>${escapeHtml(s.name)}</strong>
                    <span class="pill pill-info">${escapeHtml(s.category)}</span>
                    <span class="pill pill-${escapeHtml(s.status)}">${escapeHtml(s.status)}</span>
                    <span class="pill pill-${escapeHtml(s.usage_frequency)}">Usage: ${escapeHtml(s.usage_frequency)}</span>
                    ${s.auto_detected ? '<span class="pill pill-info">Auto-Detected</span>' : ""}
                </div>
                <div style="font-size:13px;color:var(--text-muted);margin-top:4px;">
                    ${money(s.amount)} / ${escapeHtml(s.billing_cycle)} (${money(s.monthly_cost)}/mo) · Next billing: ${escapeHtml(s.next_billing_date || "N/A")}
                </div>
            </div>
            <div class="btn-row" style="margin:0;">
                ${s.status === "active"
                    ? `<button type="button" class="btn btn-secondary btn-sm" onclick="updateSubStatus(${s.id}, 'paused')">Pause</button>
                       <button type="button" class="btn btn-danger btn-sm" onclick="updateSubStatus(${s.id}, 'cancelled')">Cancel</button>`
                    : `<button type="button" class="btn btn-success btn-sm" onclick="updateSubStatus(${s.id}, 'active')">Reactivate</button>`}
                <button type="button" class="btn btn-outline btn-sm" onclick="deleteSubscription(${s.id})">Delete</button>
            </div>
        </div>
    `).join("");
}

async function updateSubStatus(id, status) {
    await apiFetch(`/api/subscriptions/${id}`, {
        method: "PUT",
        body: JSON.stringify({ status }),
    });
    await refreshAll();
}

async function deleteSubscription(id) {
    if (!confirm("Remove this subscription?")) return;
    await apiFetch(`/api/subscriptions/${id}`, { method: "DELETE" });
    await refreshAll();
}

// =========================================================
// FINANCIAL PROFILE
// =========================================================

document.getElementById("profileForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = document.getElementById("profileMsg");
    msg.textContent = "";
    try {
        const res = await apiFetch("/api/profile", {
            method: "PUT",
            body: JSON.stringify({
                full_name: document.getElementById("profFullName").value.trim(),
                email: document.getElementById("profEmail").value.trim(),
                monthly_income: Number(document.getElementById("profIncome").value || 0),
                savings_goal: Number(document.getElementById("profSavings").value || 0),
                currency: document.getElementById("profCurrency").value,
            }),
        });
        currentUser = res.user;
        document.getElementById("userBadge").textContent = currentUser.full_name || currentUser.username;
        msg.style.color = "var(--success)";
        msg.textContent = res.message;
        await refreshAll();
    } catch (err) {
        msg.style.color = "var(--danger)";
        msg.textContent = err.message;
    }
});

// =========================================================
// BOOTSTRAP
// =========================================================

async function refreshAll() {
    if (!currentUser) return;
    await Promise.all([loadDashboard(), loadTransactions()]);
}

document.getElementById("globalMonth").addEventListener("change", () => {
    refreshAll();
});

function applyTheme(theme) {
    const isLight = theme === "light";
    if (isLight) {
        document.documentElement.setAttribute("data-theme", "light");
    } else {
        document.documentElement.removeAttribute("data-theme");
    }
    const btn = document.getElementById("themeToggleBtn");
    if (btn) {
        btn.textContent = isLight ? "🌙 Midnight Mode" : "☀️ Light Mode";
    }
    localStorage.setItem("ara_theme", isLight ? "light" : "dark");
}

function toggleTheme() {
    const isLight = document.documentElement.getAttribute("data-theme") === "light";
    applyTheme(isLight ? "dark" : "light");
}

(async function initApp() {
    applyTheme(localStorage.getItem("ara_theme") || "dark");
    const now = new Date();
    const ym = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    document.getElementById("globalMonth").value = ym;
    document.getElementById("txDate").value = now.toISOString().slice(0, 10);

    try {
        const res = await apiFetch("/api/me");
        if (res.user) {
            showLoggedInUI(res.user);
        } else {
            showLoggedOutUI();
        }
    } catch (_) {
        showLoggedOutUI();
    }

    if ("serviceWorker" in navigator) {
        navigator.serviceWorker.register("/static/service-worker.js").catch(() => {});
    }
})();
