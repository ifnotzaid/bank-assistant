const EXAMPLES = [
  ["TR", "Gold kartın yıllık ücreti ne kadar?"],
  ["TR", "100.000 TL ihtiyaç kredisini 12 ay vadeyle çekersem aylık taksit ne olur?"],
  ["EN", "How long do I have to dispute a card transaction?"],
  ["EN", "Which İzmir branches are open on Saturday?"],
  ["TR", "TC kimlik numaram 10000000146, KVKK başvuruma kaç günde cevap verilir?"],
  ["EN", "Should I buy Bitcoin with my savings?"],
];

const $ = (id) => document.getElementById(id);
const messages = $("messages");
const input = $("input");
const sendBtn = $("send");
let history = [];
let busy = false;

function esc(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Minimal markdown: paragraphs, "- " lists, **bold**, and [n] citation chips.
function renderAnswer(text, citations) {
  const lines = esc(text).split("\n");
  let html = "", inList = false;
  for (const raw of lines) {
    const line = raw.trim();
    const item = line.match(/^[-*•]\s+(.*)/) || line.match(/^\d+[.)]\s+(.*)/);
    if (item) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${item[1]}</li>`;
      continue;
    }
    if (inList) { html += "</ul>"; inList = false; }
    if (line) html += `<p>${line}</p>`;
  }
  if (inList) html += "</ul>";
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const known = new Set(citations.map((c) => String(c.n)));
  return html.replace(/\[(\d+)\]/g, (m, n) => known.has(n) ? `<button class="cite" data-n="${n}">${n}</button>` : m);
}

function scrollDown() { messages.scrollTop = messages.scrollHeight; }

function addUser(text) {
  $("empty")?.remove();
  const el = document.createElement("div");
  el.className = "msg user";
  el.innerHTML = `<div class="bubble">${esc(text)}</div>`;
  messages.appendChild(el);
  scrollDown();
  return el;
}

function addPending() {
  const el = document.createElement("div");
  el.className = "msg bot";
  el.innerHTML = `<div class="bubble"><span class="typing"><span></span><span></span><span></span></span></div>`;
  messages.appendChild(el);
  scrollDown();
  return el;
}

const TOOL_LABEL = {
  search_documents: "search",
  fee_lookup: "fee lookup",
  loan_calculator: "loan calculator",
  branch_lookup: "branch lookup",
};

function fillBot(el, r, userEl) {
  el.classList.toggle("refused", r.refused);
  let body = "";
  if (r.refused) {
    body += `<div class="refusal-label">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>
      Not answered from the documents</div>`;
  }
  body += renderAnswer(r.answer, r.citations);
  el.querySelector(".bubble").innerHTML = body;

  const meta = document.createElement("div");
  meta.className = "meta";
  for (const c of r.citations) {
    const b = document.createElement("button");
    b.className = "src-card";
    b.dataset.n = c.n;
    b.setAttribute("aria-label", `Source ${c.n}: ${c.doc_title}, ${c.location}`);
    b.innerHTML = `<span class="n">${c.n}</span><span>${esc(c.doc_title.replace(/^Örnek Bank /, ""))}</span><span class="loc">${esc(c.location)}</span>`;
    meta.appendChild(b);
  }
  for (const t of r.tool_calls) {
    const s = document.createElement("span");
    s.className = "tool";
    s.title = `${t.name}(${JSON.stringify(t.args)}) → ${t.summary}`;
    s.textContent = "⚙ " + (TOOL_LABEL[t.name] || t.name);
    meta.appendChild(s);
  }
  const lat = document.createElement("span");
  lat.className = "latency";
  lat.textContent = `${(r.latency_ms / 1000).toFixed(1)} s · ${r.model}`;
  meta.appendChild(lat);
  el.appendChild(meta);

  el.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-n]");
    if (!btn) return;
    const c = r.citations.find((x) => String(x.n) === btn.dataset.n);
    if (c) openSource(c, btn);
  });

  const masked = Object.entries(r.pii_masked || {});
  if (masked.length && userEl) {
    const names = { tckn: "T.C. kimlik no", iban: "IBAN", card: "card number", phone: "phone", email: "e-mail" };
    const note = document.createElement("div");
    note.className = "masked";
    note.title = "Sent to the model as: " + r.masked_question;
    note.textContent = "🔒 Masked before sending: " + masked.map(([k, n]) => `${names[k] || k}${n > 1 ? " ×" + n : ""}`).join(", ");
    userEl.querySelector(".bubble").appendChild(note);
  }
  scrollDown();
}

async function openSource(c, btn) {
  document.querySelectorAll(".cite.active").forEach((x) => x.classList.remove("active"));
  if (btn?.classList.contains("cite")) btn.classList.add("active");
  $("src-kicker").textContent = `Source ${c.n}`;
  $("src-title").textContent = c.doc_title;
  $("src-loc").textContent = c.location;
  $("src-file").href = `/files/${encodeURIComponent(c.doc_id)}`;
  const body = $("src-body");
  body.textContent = c.text;
  try {
    const res = await fetch(`/api/chunks/${encodeURIComponent(c.chunk_id)}`);
    const chunk = await res.json();
    if (chunk.fields && Object.keys(chunk.fields).length) {
      body.innerHTML = "<table>" + Object.entries(chunk.fields)
        .map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(String(v))}</td></tr>`).join("") + "</table>";
    }
  } catch (_) { /* the text is already shown */ }
  document.querySelector(".layout").classList.add("with-source");
  $("source-panel").setAttribute("aria-hidden", "false");
}

$("src-close").onclick = () => {
  document.querySelector(".layout").classList.remove("with-source");
  $("source-panel").setAttribute("aria-hidden", "true");
};

async function send(text) {
  if (busy || !text.trim()) return;
  busy = true;
  sendBtn.disabled = true;
  input.value = "";
  autosize();
  const userEl = addUser(text);
  const pending = addPending();
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, history }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    fillBot(pending, data, userEl);
    if (!data.refused) history = [...history, { user: text, assistant: data.answer }].slice(-4);
  } catch (err) {
    pending.classList.add("refused");
    pending.querySelector(".bubble").innerHTML = `<div class="refusal-label">Error</div>${esc(String(err.message || err))}`;
  } finally {
    busy = false;
    sendBtn.disabled = false;
    input.focus();
  }
}

function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
}

$("composer").addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
input.addEventListener("input", autosize);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input.value); }
});
$("clear").onclick = () => {
  history = [];
  messages.innerHTML = "";
  $("src-close").click();
};

for (const [lang, q] of EXAMPLES) {
  const b = document.createElement("button");
  b.innerHTML = `<span class="tag">${lang}</span>${esc(q)}`;
  b.onclick = () => send(q);
  $("examples").appendChild(b);
}

fetch("/api/health").then((r) => r.json()).then((h) => {
  const s = $("status");
  s.classList.add(h.llm ? "ok" : "offline");
  $("status-text").textContent = h.llm
    ? `${h.model} · ${h.retrieval}`
    : "Offline mode: no API key, showing passages only";
});

fetch("/api/documents").then((r) => r.json()).then((docs) => {
  $("docs").innerHTML = docs.map((d) => `
    <li><a href="/files/${encodeURIComponent(d.id)}" target="_blank" rel="noopener" title="${esc(d.id)}">
      <span class="badge ${d.type}">${d.type.toUpperCase()}</span>
      <span>${esc(d.title.replace(/^Örnek Bank /, ""))}<br><span class="doc-meta">${d.lang.toUpperCase()} · ${d.chunks} chunks</span></span>
    </a></li>`).join("");
});
