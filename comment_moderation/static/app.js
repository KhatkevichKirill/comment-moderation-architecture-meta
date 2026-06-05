const state = {
  reviewStatus: "all",
};

const $ = (selector) => document.querySelector(selector);

function text(value) {
  if (value === null || value === undefined || value === "") return "none";
  return String(value);
}

function shortDate(value) {
  if (!value) return "none";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function badge(value) {
  const v = text(value);
  return `<span class="badge ${v}">${v}</span>`;
}

function escapeHtml(value) {
  return text(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${body}`);
  }
  return response.json();
}

function renderSummary(data) {
  $("#m-comments").textContent = data.comments_total ?? 0;
  $("#m-harmful").textContent = data.labels_harmful ?? 0;
  $("#m-pending").textContent = data.review_pending ?? 0;
  $("#m-checking").textContent = data.review_for_checking ?? 0;
  $("#m-dryrun").textContent = data.dry_run_actions ?? 0;
  $("#m-errors").textContent = data.error_events ?? 0;
}

function renderLabels(rows) {
  const total = rows.reduce((sum, row) => sum + Number(row.comments_total || 0), 0) || 1;
  $("#labels-chart").innerHTML = rows.length
    ? rows.map((row) => {
        const count = Number(row.comments_total || 0);
        const width = Math.max(2, Math.round((count / total) * 100));
        return `
          <div class="bar-row">
            <span>${escapeHtml(row.label_class)}</span>
            <div class="bar-track"><div class="bar-fill" style="width: ${width}%"></div></div>
            <strong>${count}</strong>
          </div>
        `;
      }).join("")
    : `<div class="empty">No labels yet.</div>`;
}

function renderSources(rows) {
  $("#sources-body").innerHTML = rows.map((row) => `
    <tr>
      <td>${escapeHtml(row.source_key)}</td>
      <td>${escapeHtml(row.platform)}</td>
      <td>${escapeHtml(row.source_type)}</td>
      <td>${row.comments_total ?? 0}</td>
      <td>${row.enabled ? badge("enabled") : badge("disabled")}</td>
    </tr>
  `).join("");
}

function renderComments(rows) {
  $("#comments-body").innerHTML = rows.map((row) => `
    <tr>
      <td>${row.comment_id}</td>
      <td>${escapeHtml(row.source_key)}</td>
      <td>${escapeHtml(row.author_name)}</td>
      <td>${badge(row.label_class || "unlabelled")}</td>
      <td>${row.is_hidden ? "yes" : "no"}</td>
      <td class="body-cell">${escapeHtml(row.body)}</td>
    </tr>
  `).join("");
}

function renderReview(rows) {
  $("#review-list").innerHTML = rows.length
    ? rows.map((row) => `
      <article class="review-item">
        <div class="review-main">
          <div>
            <div class="meta">
              <span>#${row.queue_id}</span>
              <span>${escapeHtml(row.source_key)}</span>
              <span>${escapeHtml(row.author_name)}</span>
              ${badge(row.status)}
              ${badge(row.label_class || "unlabelled")}
            </div>
            <p>${escapeHtml(row.body)}</p>
          </div>
        </div>
        <div class="review-actions">
          <button type="button" data-review="${row.queue_id}" data-action="approved">Approve</button>
          <button type="button" data-review="${row.queue_id}" data-action="rejected">Reject</button>
          <button type="button" data-review="${row.queue_id}" data-action="expired">Expire</button>
          <button type="button" data-review="${row.queue_id}" data-action="for_checking">For checking</button>
        </div>
      </article>
    `).join("")
    : `<div class="empty">No review items for this filter.</div>`;
}

function renderRunList(selector, rows, kind) {
  $(selector).innerHTML = rows.length
    ? rows.map((row) => {
        const id = row.run_id ?? row.classifier_run_id ?? row.moderation_run_id;
        const count = kind === "collection"
          ? `${row.comments_new || 0} new / ${row.comments_fetched || 0} fetched`
          : kind === "classifier"
            ? `${row.comments_success || 0} labelled / ${row.comments_selected || 0} selected`
            : `${row.skipped || 0} skipped / ${row.candidates || 0} candidates`;
        return `
          <article class="run-item">
            <div class="run-main">
              <div>
                <div class="meta">
                  <span>#${id}</span>
                  <span>${escapeHtml(row.source_key || "all")}</span>
                  ${badge(row.status)}
                </div>
                <p>${count}</p>
              </div>
            </div>
            <div class="meta"><span>${shortDate(row.started_at)}</span></div>
          </article>
        `;
      }).join("")
    : `<div class="empty">No runs yet.</div>`;
}

function renderActions(rows) {
  $("#actions-body").innerHTML = rows.map((row) => `
    <tr>
      <td>${row.action_id}</td>
      <td>${escapeHtml(row.source_key)}</td>
      <td>${escapeHtml(row.action_type)}</td>
      <td>${badge(row.status)}</td>
      <td>${row.dry_run ? "yes" : "no"}</td>
      <td class="body-cell">${escapeHtml(row.body)}</td>
    </tr>
  `).join("");
}

function renderErrors(rows) {
  $("#errors-body").innerHTML = rows.length
    ? rows.map((row) => `
      <tr>
        <td>${shortDate(row.created_at)}</td>
        <td>${badge(row.severity)}</td>
        <td>${escapeHtml(row.component)}</td>
        <td>${escapeHtml(row.error_code)}</td>
        <td class="body-cell">${escapeHtml(row.message)}</td>
      </tr>
    `).join("")
    : `<tr><td colspan="5" class="empty">No error events.</td></tr>`;
}

async function decideReview(queueId, status) {
  await api(`/api/review-queue/${queueId}`, {
    method: "PATCH",
    body: JSON.stringify({
      status,
      decided_by: "dashboard",
      decision_note: "",
    }),
  });
  await loadReview();
  await loadSummary();
}

async function loadSummary() {
  renderSummary(await api("/api/summary"));
}

async function loadOverview() {
  const [labels, sources] = await Promise.all([api("/api/labels"), api("/api/sources")]);
  renderLabels(labels);
  renderSources(sources);
}

async function loadReview() {
  renderReview(await api(`/api/review-queue?status=${state.reviewStatus}&limit=50`));
}

async function loadRuns() {
  const [collection, classifier, moderation] = await Promise.all([
    api("/api/runs/collection"),
    api("/api/runs/classifier"),
    api("/api/runs/moderation"),
  ]);
  renderRunList("#collection-runs", collection, "collection");
  renderRunList("#classifier-runs", classifier, "classifier");
  renderRunList("#moderation-runs", moderation, "moderation");
}

async function loadAll() {
  $("#last-updated").textContent = "Refreshing";
  const [comments, actions, errors] = await Promise.all([
    api("/api/comments"),
    api("/api/actions"),
    api("/api/errors"),
    loadSummary(),
    loadOverview(),
    loadReview(),
    loadRuns(),
  ]);
  renderComments(comments);
  renderActions(actions);
  renderErrors(errors);
  $("#last-updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
}

document.addEventListener("click", (event) => {
  const tab = event.target.closest(".tab");
  if (tab) {
    document.querySelectorAll(".tab").forEach((el) => el.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((el) => el.classList.remove("active"));
    tab.classList.add("active");
    $(`#${tab.dataset.tab}`).classList.add("active");
    return;
  }

  const reviewButton = event.target.closest("[data-review]");
  if (reviewButton) {
    decideReview(reviewButton.dataset.review, reviewButton.dataset.action).catch((error) => {
      $("#last-updated").textContent = `Action failed: ${error.message}`;
    });
  }
});

$("#review-status").addEventListener("change", (event) => {
  state.reviewStatus = event.target.value;
  loadReview().catch((error) => {
    $("#last-updated").textContent = `Review load failed: ${error.message}`;
  });
});

$("#refresh").addEventListener("click", () => {
  loadAll().catch((error) => {
    $("#last-updated").textContent = `Refresh failed: ${error.message}`;
  });
});

loadAll().catch((error) => {
  $("#last-updated").textContent = `Load failed: ${error.message}`;
});
