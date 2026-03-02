const API = "";

// DOM refs
const loginBtn      = document.getElementById("login-btn");
const authStatus    = document.getElementById("auth-status");
const mainContent   = document.getElementById("main-content");
const analyzeBtn    = document.getElementById("analyze-btn");
const queryInput    = document.getElementById("query-input");
const maxResults    = document.getElementById("max-results");
const loading       = document.getElementById("loading");
const resultsSection = document.getElementById("results-section");
const emailList     = document.getElementById("email-list");
const summaryText   = document.getElementById("summary-text");
const selectAllBtn  = document.getElementById("select-all-btn");
const applyBtn      = document.getElementById("apply-btn");

let currentActions = [];
let activeFilter = "all";

// ─── Init ────────────────────────────────────────────────────────────────────

async function init() {
  const { authenticated } = await fetch(`${API}/auth/status`).then(r => r.json());
  if (authenticated) {
    authStatus.textContent = "Connected";
    loginBtn.classList.add("hidden");
    mainContent.classList.remove("hidden");
  } else {
    authStatus.textContent = "Not connected";
    loginBtn.classList.remove("hidden");
  }
}

// ─── Analyze ─────────────────────────────────────────────────────────────────

analyzeBtn.addEventListener("click", async () => {
  const query = queryInput.value.trim();
  const max = maxResults.value;

  resultsSection.classList.add("hidden");
  loading.classList.remove("hidden");
  analyzeBtn.disabled = true;

  try {
    const params = new URLSearchParams({ max_results: max });
    if (query) params.set("query", query);

    const data = await fetch(`${API}/emails/analyze?${params}`, { method: "POST" })
      .then(r => {
        if (!r.ok) throw new Error(`Server error: ${r.status}`);
        return r.json();
      });

    currentActions = data;
    renderResults(data);
  } catch (err) {
    showToast("Error: " + err.message);
  } finally {
    loading.classList.add("hidden");
    analyzeBtn.disabled = false;
  }
});

// ─── Render ──────────────────────────────────────────────────────────────────

function renderResults(actions) {
  const filtered = activeFilter === "all"
    ? actions
    : actions.filter(a => a.action === activeFilter);

  emailList.innerHTML = "";
  filtered.forEach(a => emailList.appendChild(createCard(a)));

  const counts = {};
  actions.forEach(a => { counts[a.action] = (counts[a.action] || 0) + 1; });
  const parts = Object.entries(counts).map(([k, v]) => `${v} ${k}`);
  summaryText.textContent = `${actions.length} emails — ${parts.join(", ")}`;

  resultsSection.classList.remove("hidden");
}

function createCard(action) {
  const li = document.createElement("li");
  li.className = "email-card";
  li.dataset.emailId = action.email_id;
  li.dataset.action = action.action;

  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.checked = action.action !== "keep";
  checkbox.addEventListener("change", () => li.classList.toggle("selected", checkbox.checked));
  if (checkbox.checked) li.classList.add("selected");

  const body = document.createElement("div");
  body.className = "email-body";

  const header = document.createElement("div");
  header.className = "email-header";
  header.innerHTML = `<span class="email-subject">${escHtml(action.subject)}</span>
    <span class="email-sender">${escHtml(action.sender)}</span>`;

  const snippet = document.createElement("div");
  snippet.className = "email-snippet";
  snippet.textContent = action.reason;

  const actionRow = document.createElement("div");
  actionRow.className = "email-action";

  const labelText = action.action === "label" && action.label
    ? `label: ${action.label}`
    : action.action;

  actionRow.innerHTML = `
    <span class="badge badge-${action.action}">${labelText}</span>
    <span class="confidence">${action.confidence} confidence</span>`;

  if (action.action === "unsubscribe" && action.unsubscribe_link) {
    const link = document.createElement("a");
    link.href = action.unsubscribe_link;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.className = "unsubscribe-link";
    link.textContent = "Unsubscribe";
    actionRow.appendChild(link);
  }

  body.append(header, snippet, actionRow);
  li.append(checkbox, body);
  return li;
}

// ─── Tabs ────────────────────────────────────────────────────────────────────

document.getElementById("filter-tabs").addEventListener("click", e => {
  const tab = e.target.closest(".tab");
  if (!tab) return;
  document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
  tab.classList.add("active");
  activeFilter = tab.dataset.filter;
  renderResults(currentActions);
});

// ─── Select all ──────────────────────────────────────────────────────────────

selectAllBtn.addEventListener("click", () => {
  const cards = document.querySelectorAll(".email-card");
  const allChecked = [...cards].every(c => c.classList.contains("selected"));
  cards.forEach(card => {
    const cb = card.querySelector("input[type=checkbox]");
    cb.checked = !allChecked;
    card.classList.toggle("selected", !allChecked);
  });
});

// ─── Apply ───────────────────────────────────────────────────────────────────

applyBtn.addEventListener("click", async () => {
  const selected = [...document.querySelectorAll(".email-card.selected")];
  if (!selected.length) { showToast("No emails selected."); return; }

  const actions = selected.map(card => {
    const original = currentActions.find(a => a.email_id === card.dataset.emailId);
    return { email_id: card.dataset.emailId, action: card.dataset.action, label: original?.label };
  });

  applyBtn.disabled = true;
  applyBtn.textContent = "Applying…";

  try {
    const result = await fetch(`${API}/emails/apply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actions }),
    }).then(r => r.json());

    const done  = result.results.filter(r => r.status === "done").length;
    const errors = result.results.filter(r => r.status === "error").length;
    showToast(`Done: ${done} applied${errors ? `, ${errors} failed` : ""}.`);

    // Remove applied cards
    selected.forEach(card => card.remove());
    currentActions = currentActions.filter(a => !actions.find(x => x.email_id === a.email_id));
    summaryText.textContent = `${currentActions.length} remaining`;
  } catch (err) {
    showToast("Error: " + err.message);
  } finally {
    applyBtn.disabled = false;
    applyBtn.textContent = "Apply Selected Actions";
  }
});

// ─── Helpers ─────────────────────────────────────────────────────────────────

function escHtml(str) {
  return (str ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

let toastTimer;
function showToast(msg) {
  let toast = document.getElementById("toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "toast";
    document.body.appendChild(toast);
  }
  toast.textContent = msg;
  toast.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add("hidden"), 3500);
}

init();
