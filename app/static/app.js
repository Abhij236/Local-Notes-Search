const queryEl = document.getElementById("query");
const pathPrefixEl = document.getElementById("pathPrefix");
const fileTypeEl = document.getElementById("fileType");
const sortEl = document.getElementById("sort");
const resultsEl = document.getElementById("results");
const statusEl = document.getElementById("status");
const reindexBtn = document.getElementById("reindexBtn");

let debounceTimer = null;

function esc(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatUnix(ts) {
  if (!ts) return "-";
  return new Date(ts * 1000).toLocaleString();
}

function renderResults(results) {
  resultsEl.innerHTML = "";
  if (!results.length) {
    const li = document.createElement("li");
    li.textContent = "No results";
    li.className = "muted";
    resultsEl.appendChild(li);
    return;
  }

  for (const item of results) {
    const li = document.createElement("li");
    const encodedPath = item.path
      .split("/")
      .map((part) => encodeURIComponent(part))
      .join("/");
    li.innerHTML = `
      <div><a href="/note/${encodedPath}"><strong>${esc(item.title)}</strong></a></div>
      <div class="meta">${esc(item.path)} · modified ${formatUnix(item.mtime)}</div>
      <div>${item.snippet || ""}</div>
    `;
    resultsEl.appendChild(li);
  }
}

async function refreshStatus() {
  const res = await fetch("/api/status");
  const data = await res.json();
  statusEl.textContent = `Indexed notes: ${data.total_notes}, links: ${data.total_links}, last index: ${formatUnix(data.last_index_time)}`;
}

async function runSearch() {
  const q = queryEl.value.trim();
  if (!q) {
    resultsEl.innerHTML = "";
    return;
  }

  const params = new URLSearchParams({
    q,
    sort: sortEl.value,
  });
  if (pathPrefixEl.value.trim()) params.set("path_prefix", pathPrefixEl.value.trim());
  if (fileTypeEl.value) params.set("type", fileTypeEl.value);

  const res = await fetch(`/api/search?${params.toString()}`);
  const data = await res.json();
  renderResults(data.results || []);
}

function scheduleSearch() {
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(runSearch, 300);
}

reindexBtn?.addEventListener("click", async () => {
  reindexBtn.disabled = true;
  statusEl.textContent = "Reindexing...";
  try {
    const res = await fetch("/api/reindex", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full: false }),
    });
    const data = await res.json();
    statusEl.textContent = `Reindex done: scanned=${data.scanned}, inserted=${data.inserted}, updated=${data.updated}, unchanged=${data.unchanged}, deleted=${data.deleted}`;
    await refreshStatus();
    await runSearch();
  } finally {
    reindexBtn.disabled = false;
  }
});

queryEl?.addEventListener("input", scheduleSearch);
pathPrefixEl?.addEventListener("input", scheduleSearch);
fileTypeEl?.addEventListener("change", scheduleSearch);
sortEl?.addEventListener("change", scheduleSearch);

refreshStatus();
