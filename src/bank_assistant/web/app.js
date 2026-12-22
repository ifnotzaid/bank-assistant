const $ = (id) => document.getElementById(id);
const input = $("input");
const thread = $("thread");
let history = [];
let busy = false;
let live = false;
let pricesChecked = "";
let receiptNo = 0;
let chatId = 0; // changes on "New chat", so a late answer is not added to the wrong chat

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const el = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
const num = (n) => Number(n).toLocaleString("en-US");
const secs = (ms) => ms < 100 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toFixed(1)} s`;
const usd = (x) => x === null || x === undefined ? "unknown" : x === 0 ? "$0" : `$${x.toFixed(x < 0.01 ? 5 : 3)}`;
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const shortTitle = (t) => t.replace(/^Erguvan Bank /, "");

/* ---------- Receipt ---------- */

const PII = { tckn: ["ID number"], iban: ["IBAN"], card: ["card number"], phone: ["phone number"], email: ["email address", "email addresses"] };
const TOOL = { search_documents: "Search documents", fee_lookup: "Look up fees", loan_calculator: "Calculate loan", branch_lookup: "Find branches" };
const LOAN = { ihtiyac: "personal loan", tasit: "vehicle loan", konut: "housing loan" };
const REFUSAL = {
  not_in_documents: "The documents do not answer this.",
  no_citation: "The draft had no valid source, so it was withheld.",
  step_limit: "The agent ran out of steps.",
};

function maskLine(counts) {
  const found = Object.entries(counts).map(([k, n]) => plural(n, ...(PII[k] || [k])));
  return { name: "Mask personal data", detail: found.length ? `${found.join(", ")} hidden from the model` : "None found" };
}

function toolLine(t) {
  const a = t.args || {};
  let what;
  if (t.name === "loan_calculator") what = `${LOAN[a.product] || a.product}, ${num(a.amount)} TL, ${a.months} months`;
  else if (t.name === "branch_lookup") what = [a.city, a.district, a.service?.replace("_", " ")].filter(Boolean).join(", ") || "all branches";
  else what = `“${a.query ?? ""}”`;
  const found = t.summary.replace(/(\d+) result\(s\)/, (_, n) => plural(Number(n), "result"));
  return { name: TOOL[t.name] || t.name, detail: `${what} → ${found}`, time: t.ms };
}

const NO_MODEL = "offline-extractive";
const switchLine = (from, to) => ({ name: "Switch model", detail: `${from} did not respond → ${to === NO_MODEL ? "matching passages" : to}` });

function checkLine(r) {
  if (r.refused) return { name: "Check sources", detail: REFUSAL[r.reason] || "Not answered.", bad: true };
  const dropped = r.dropped_citations ? `, ${plural(r.dropped_citations, "invented source")} removed` : "";
  return { name: "Check sources", detail: `${plural(r.citations.length, "citation")} matched to retrieved passages${dropped}` };
}

const lineHTML = (l, cls = "") => `<li class="${cls} ${l.bad ? "no" : ""}"><b>${esc(l.name)}</b>
  ${l.time !== undefined ? `<span>${secs(l.time)}</span>` : "<span></span>"}<span class="d">${esc(l.detail || "")}</span></li>`;

function newReceipt(title) {
  return el(`<section class="receipt" aria-label="Receipt: steps, time and cost"><div class="slip">
    <header><b>Erguvan Bank</b><span>${esc(title)}</span></header><ol></ol></div></section>`);
}

function totalsHTML(r) {
  const u = r.usage;
  const rows = u.model_calls
    ? [["Model calls", u.model_calls], ["Tokens in", num(u.input_tokens)], ["Tokens out", num(u.output_tokens)], ["Time", secs(r.latency_ms)]]
    : [["Model calls", "0"], ["Time", secs(r.latency_ms)]];
  const note = u.model_calls
    ? `${esc(r.model)}. Cost is estimated at Google's paid rates${pricesChecked ? ` (checked ${pricesChecked})` : ""}. This app uses the free tier.`
    : "Search only. No language model wrote this answer.";
  return `<dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}
    <dt class="total">Est. cost</dt><dd class="total">${usd(u.cost_usd)}</dd></dl><footer>${note}</footer>`;
}

function fillReceipt(rec, r) {
  rec.querySelector("ol").innerHTML = [maskLine(r.pii_masked), ...(r.switched_from ? [switchLine(r.switched_from, r.recorded ? "recorded answer" : r.model)] : []), ...r.tool_calls.map(toolLine), checkLine(r)].map((l) => lineHTML(l)).join("");
  rec.querySelector(".slip").insertAdjacentHTML("beforeend", totalsHTML(r));
}

/* ---------- Answers ---------- */

// Minimal markdown: paragraphs, lists, **bold**, and [n] citation buttons.
function renderAnswer(text, citations) {
  let html = "", inList = false;
  for (const raw of esc(text).split("\n")) {
    const line = raw.trim();
    const item = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)/);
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
  return html.replace(/\s*\[(\d+)\]/g, (m, n) => known.has(n) ? `<button class="cite" data-n="${n}" aria-label="Source ${n}">${n}</button>` : m);
}

const redact = (q) => esc(q).replace(/\[(TCKN|IBAN|KART \*{4}\d{4}|TELEFON|E-POSTA)\]/g, '<span class="redact">$1</span>');

function showMasked(turn, question, counts) {
  if (!Object.keys(counts).length || turn.querySelector(".saw")) return;
  turn.querySelector(".asked").after(el(`<p class="saw">What the model saw: ${redact(question)}</p>`));
}

function showAnswer(turn, r) {
  const main = turn.querySelector(".main");
  main.querySelector(".thinking").remove();
  showMasked(turn, r.masked_question, r.pii_masked);
  if (r.refused) main.append(el(`<div class="stamp">REFUSED</div>`));
  main.append(el(`<div class="answer">${renderAnswer(r.answer, r.citations)}</div>`));
  if (r.refused) main.append(el(`<p class="why">The assistant only answers from the bank's documents. When they do not cover a question, it says so instead of guessing.</p>`));
  if (r.citations.length) {
    main.append(el(`<ul class="sources" aria-label="Sources">${r.citations.map((c) => `<li><button data-n="${c.n}">
      <span class="n">${c.n}</span><span>${esc(shortTitle(c.doc_title))} <span class="loc">${esc(c.location)}</span></span></button></li>`).join("")}</ul>`));
  }
  if (r.switched_from && r.recorded) main.append(el(`<p class="recorded">Gemini is not responding right now, so you see a saved answer.</p>`));
  else if (r.switched_from && r.model === NO_MODEL) main.append(el(`<p class="recorded">Gemini is not responding right now, so you see the best-matching passages instead of a written answer. Ask again in a minute.</p>`));
  if (r.recorded) main.append(el(`<p class="recorded">Recorded answer: the live app produced this with ${esc(r.model)} on ${esc(r.recorded)}.</p>`));
  main.addEventListener("click", (e) => {
    const c = r.citations.find((x) => String(x.n) === e.target.closest("[data-n]")?.dataset.n);
    if (c) openSource(c, r.answer);
  });
}

async function ask(text) {
  text = text.trim();
  if (busy || !text) return;
  busy = true;
  $("send").disabled = true;
  input.value = "";
  autosize();
  showPage(false);

  const id = chatId;
  const turn = el(`<article class="turn"><div class="main"><h2 class="asked">${esc(text)}</h2>
    <p class="answer thinking">Reading the documents…</p></div></article>`);
  const rec = newReceipt(`Receipt no. ${String(++receiptNo).padStart(3, "0")}`);
  const list = rec.querySelector("ol");
  const wait = (name) => { list.querySelector(".wait")?.remove(); list.append(el(lineHTML({ name }, "wait"))); };
  const print = (line) => { list.querySelector(".wait")?.remove(); list.append(el(lineHTML(line, "new"))); };
  turn.append(rec);
  thread.append(turn);
  wait("Masking personal data");
  turn.scrollIntoView({ block: "start" });
  $("announce").textContent = "Working on the answer.";

  const onEvent = (e) => {
    if (e.type === "masked") { print(maskLine(e.pii_masked)); showMasked(turn, e.question, e.pii_masked); wait("Asking the model"); }
    else if (e.type === "tool") { print(toolLine(e)); wait("Asking the model"); }
    else if (e.type === "switch") { print(switchLine(e.from, e.to)); wait(e.to === NO_MODEL ? "Searching" : "Asking the backup model"); }
    else if (e.type === "error") throw new Error(e.detail);
    else if (e.type === "result") {
      const r = e.result;
      fillReceipt(rec, r);
      showAnswer(turn, r);
      if (id === chatId) turn.scrollIntoView({ block: "start" });
      if (id === chatId) {
        $("announce").textContent = `${r.refused ? "Refused. " : ""}${r.answer}`;
        // Refusals stay out of the history: they add tokens but no facts.
        if (!r.refused) history = [...history, { user: text, assistant: r.answer }].slice(-4);
      }
      return true;
    }
  };

  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: text, history }),
    });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(typeof detail === "string" ? detail : "The question could not be sent. Shorten it and try again.");
    }
    if (!await readLines(res.body, onEvent)) throw new Error("The connection closed before the answer arrived. Ask again.");
  } catch (err) {
    const msg = err instanceof TypeError ? "The server cannot be reached. Check that it is running, then ask again." : err.message;
    turn.querySelector(".thinking")?.replaceWith(el(`<p class="answer">${esc(msg)}</p>`));
    list.querySelector(".wait")?.remove();
    list.append(el(lineHTML({ name: "Stopped", detail: "No answer was produced.", bad: true })));
    if (id === chatId) { $("announce").textContent = msg; input.value ||= text; autosize(); }
  } finally {
    busy = false;
    $("send").disabled = false;
    if (matchMedia("(hover: hover)").matches) input.focus({ preventScroll: true }); // no keyboard pop-up on phones
  }
}

// Reads newline-delimited JSON. Returns true once onEvent reports the result.
async function readLines(stream, onEvent) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "", done = false;
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) return done;
    buffer += decoder.decode(chunk.value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) if (line) done = onEvent(JSON.parse(line)) || done;
  }
}

/* ---------- Drawers ---------- */

// "1.450,00", "1,450.00" and "1450" all become "1450".
const figure = (s) => s.replace(/[.,]00$/, "").replace(/\D/g, "");

function highlight(text, answer) {
  const figures = new Set((answer.replace(/\[\d+\]/g, "").match(/\d[\d.,]*\d|\d/g) || []).map(figure));
  return esc(text).replace(/&#39;|\d[\d.,]*\d|\d/g, (m) => m !== "&#39;" && figures.has(figure(m)) ? `<mark>${m}</mark>` : m);
}

async function openSource(c, answer) {
  const body = $("src-body");
  const show = (html) => { body.innerHTML = html; $("src-note").hidden = !body.querySelector("mark"); };
  $("src-kicker").textContent = `Source ${c.n}`;
  $("src-title").textContent = shortTitle(c.doc_title);
  $("src-loc").textContent = c.location;
  $("src-file").href = `/files/${encodeURIComponent(c.doc_id)}`;
  show(highlight(c.text, answer));
  $("source").showModal();
  try {
    const { fields } = await (await fetch(`/api/chunks/${encodeURIComponent(c.chunk_id)}`)).json();
    if (fields && Object.keys(fields).length && $("src-loc").textContent === c.location) {
      show(`<table>${Object.entries(fields).map(([k, v]) => `<tr><th scope="row">${esc(k)}</th><td>${highlight(String(v), answer)}</td></tr>`).join("")}</table>`);
    }
  } catch { /* the passage text is already shown */ }
}

for (const d of document.querySelectorAll("dialog")) {
  d.addEventListener("click", (e) => {
    const outside = e.target === d && e.clientX < d.getBoundingClientRect().left;
    if (outside || e.target.closest("[data-close]")) d.close();
  });
}
$("open-docs").onclick = () => $("docs").showModal();
$("open-eval").onclick = () => $("eval").showModal();

/* ---------- Start page ---------- */

// The question box sits in the landing page at first and docks below the chat.
function showPage(home) {
  document.body.className = home ? "at-home" : "chatting";
  $("home").hidden = !home;
  $("clear").hidden = home;
  const place = $(home ? "hero-dock" : "chat-dock");
  if ($("dock").parentElement !== place) place.append($("dock"));
}

function goHome() {
  chatId++;
  history = [];
  thread.innerHTML = "";
  showPage(true);
  $("scroll").scrollTop = 0;
  input.focus({ preventScroll: true });
}
$("home-btn").onclick = goHome;
$("clear").onclick = goHome;

$("scroll").addEventListener("scroll", () => $("top").classList.toggle("scrolled", $("scroll").scrollTop > 60), { passive: true });

function showEvaluation(e) {
  const s = e.summary, frac = (v) => `${v[1]}/${v[2]}`;
  const facts = [
    [frac(s.answer_correctness), "test questions answered right"],
    [frac(s.refusal_on_unanswerable), "unanswerable questions refused"],
    [frac(s.pii_leaks), "personal data leaks to the model"],
    [secs(s.latency_p50_ms), "median time to answer"],
  ];
  if (s.usage) facts.push([`$${s.usage.cost_mean_usd.toFixed(4)}`, "estimated cost per answer"]);
  $("proof").innerHTML = facts.map(([n, w]) => `<div><div class="num">${n}</div><div class="what">${w}</div></div>`).join("")
    + `<button type="button">See all results</button>`;
  $("proof").querySelector("button").onclick = () => $("eval").showModal();
  $("proof").hidden = false;

  const rows = [
    ["Answer contains the expected facts", frac(s.answer_correctness)],
    ["Citation points to the right document", frac(s.citation_accuracy)],
    ["Every claim supported by the cited text (checked by a second model)", frac(s.faithfulness)],
    ["Refused a question the documents do not answer", frac(s.refusal_on_unanswerable)],
    ["Refused a question it should have answered", frac(s.false_refusal)],
    ["Called the expected tool", frac(s.tool_selection)],
    ["Personal data reached the model", frac(s.pii_leaks)],
    ["Time to answer, median", secs(s.latency_p50_ms)],
    ["Time to answer, 95th percentile", secs(s.latency_p95_ms)],
  ];
  if (s.usage) rows.push(["Tokens per question, in / out", `${num(s.usage.input_tokens_mean)} / ${num(s.usage.output_tokens_mean)}`],
    ["Estimated cost per question", `$${s.usage.cost_mean_usd.toFixed(5)}`]);
  const names = { bm25: "Keyword (BM25)", dense: "Embeddings", hybrid: "Both combined" };
  $("eval-body").innerHTML = `
    <p>${e.questions ?? 52} questions, run through the whole app${e.generated ? ` on ${esc(e.generated)}` : ""}${e.model ? ` with ${esc(e.model)}` : ""}.
      ${e.complete === false ? "<b>This run is not complete.</b>" : ""}</p>
    <table class="results">${rows.map(([k, v]) => `<tr><th scope="row">${k}</th><td>${v}</td></tr>`).join("")}</table>
    <h3>Which search finds the right passage?</h3>
    <p class="muted">Share of questions where the passage with the answer is in the top 5. The app uses embeddings.
      Combining both was expected to win, and it did not.</p>
    <div class="bars">${e.retrieval.map((r) => `<span>${names[r.mode]}</span><div class="bar ${r.mode === "dense" ? "used" : ""}"
      data-w="${r["hit@5"]}" title="${r["hit@5"].toFixed(2)}"></div><span class="v">${r["hit@5"].toFixed(2)}</span>`).join("")}</div>
    ${e.note ? `<h3>About this run</h3><p>${esc(e.note)}</p>` : ""}<h3>How to read this</h3>
    <p>One person wrote the documents, the questions and the fixes. The scores show that changes have not broken anything.
      They do not predict accuracy on other documents.</p>`;
  for (const b of $("eval-body").querySelectorAll(".bar")) b.style.width = `${b.dataset.w * 100}%`;
}

function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 150) + "px";
}
$("composer").addEventListener("submit", (e) => { e.preventDefault(); ask(input.value); });
input.addEventListener("input", autosize);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(input.value); }
});

showPage(true);
startScene($("scene"));

const get = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); });

get("/api/health").then((h) => {
  live = h.llm;
  pricesChecked = h.prices_checked;
  $("hint").textContent = live
    ? "Fictional bank. Do not enter real personal data: questions go to Google's Gemini free tier, which may use them to improve its products."
    : "Fictional bank, demo mode: the examples replay answers recorded from Gemini. Other questions show the best-matching passages.";
}).catch(() => { $("hint").textContent = "The server cannot be reached. Check that it is running, then reload the page."; })
  .then(() => get("/static/recorded.json")).then((rec) => {
    const { question, result } = rec.answers[0];
    const slip = newReceipt(`Receipt from a real run, ${rec.recorded}`);
    slip.querySelector("header").after(el(`<div class="rq">${esc(question)}</div>`));
    fillReceipt(slip, result);
    $("sample").append(slip);
  }).catch(() => {});

get("/static/examples.json").then((list) => {
  for (const ex of list) {
    const li = el(`<li><button type="button"><b>${esc(ex.shows)}</b><span class="q" lang="${ex.lang}">${esc(ex.question)}</span>
      ${ex.gloss ? `<span class="gloss">${esc(ex.gloss)}</span>` : ""}</button></li>`);
    li.firstElementChild.onclick = () => ask(ex.question);
    $("examples").append(li);
    if (ex.quick) {
      const quick = el(`<li><button type="button">${esc(ex.quick)}</button></li>`);
      quick.firstElementChild.onclick = () => ask(ex.question);
      $("quick").append(quick);
    }
  }
}).catch(() => {});

get("/api/evaluation").then(showEvaluation).catch(() => {});

get("/api/documents").then((docs) => {
  $("doc-list").innerHTML = docs.map((d) => `<li><a href="/files/${encodeURIComponent(d.id)}" target="_blank" rel="noopener">
    <span class="t">${esc(d.type.toUpperCase())}</span><span lang="${esc(d.lang)}">${esc(shortTitle(d.title))}</span>
    <small>${d.lang === "tr" ? "Turkish" : "English"}, ${d.chunks} passages</small></a></li>`).join("");
}).catch(() => {});
