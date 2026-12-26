/* QA Sentinel — application views. */

import {
  api,
  confirmDialog,
  esc,
  fmtDate,
  fmtDuration,
  icon,
  navigate,
  plural,
  severityChip,
  statusChip,
  state,
  toast,
} from "./core.js";
import { projectModal, testModal } from "./modals.js";

/* ------------------------------------------------------------------ pieces */
function statCard({ label, value, suffix = "", note, fill = 0.3, chip = "" }) {
  return `<div class="stat" style="--fill:${Math.max(0.04, Math.min(1, fill))}">
    <div class="stat-label"><span class="eyebrow">${esc(label)}</span>${chip}</div>
    <div class="stat-value">${esc(value)}${suffix ? `<small>${esc(suffix)}</small>` : ""}</div>
    <div class="stat-note">${esc(note || "")}</div>
  </div>`;
}

function emptyState({ mark, title, text, action = "" }) {
  return `<div class="empty">
    <div class="empty-mark">${esc(mark)}</div>
    <h3>${esc(title)}</h3>
    <p>${esc(text)}</p>
    ${action}
  </div>`;
}

function engineCard(status) {
  const ready = Boolean(status?.ready ?? status?.ok);
  return `<div class="engine-card ${ready ? "" : "warn"}">
    <span class="eyebrow">Browser engine</span>
    <strong>${ready ? "Playwright · Chromium ready" : "Engine needs attention"}</strong>
    <p>${ready ? "Headless runs execute for real against the target URL." : esc(status?.reason || "Chromium not detected on the runner.")}</p>
  </div>`;
}

function aiCard() {
  const ai = state.meta?.ai;
  return `<div class="engine-card ${ai?.enabled ? "" : "warn"}">
    <span class="eyebrow">Analysis layer</span>
    <strong>${ai?.enabled ? `AI assisted · ${esc(ai.model)}` : "Deterministic rule engine"}</strong>
    <p>${ai?.enabled
      ? "Model output is constrained to captured evidence; it never decides pass or fail."
      : "No API key configured, so generation and analysis stay fully deterministic."}</p>
  </div>`;
}

function passRate(run) {
  const total = run.total || 0;
  return total ? Math.round(((run.passed || 0) / total) * 100) : 0;
}

/* --------------------------------------------------------------- dashboard */
export const Dashboard = {
  async render() {
    const [overview, projects] = await Promise.all([api("/overview"), api("/projects")]);
    const stats = overview.stats;
    const trend = overview.trend || [];
    const severity = overview.severity || {};
    const first = state.user?.name?.split(" ")[0] || "tester";

    const maxTotal = Math.max(1, ...trend.map((row) => row.total || 1));
    const bars = trend.length
      ? `<div class="bars" role="img" aria-label="Pass and fail split for recent runs">
          ${trend
            .map((row) => {
              const total = row.total || 1;
              const height = Math.round(((total / maxTotal) * 100) || 6);
              const passH = total ? Math.round(((row.passed || 0) / total) * height) : 0;
              const failH = Math.max(total ? 2 : 0, height - passH);
              return `<div class="bar-col" title="${esc(row.project)} · ${row.passed} passed, ${row.failed} failed">
                <div class="bar-seg bar-fail" style="height:${failH}%"></div>
                <div class="bar-seg bar-pass" style="height:${passH}%"></div>
              </div>`;
            })
            .join("")}
        </div>
        <div class="bar-axis">${trend.map((row) => `<span title="${esc(row.label)}">${esc(row.label.slice(0, 6))}</span>`).join("")}</div>
        <div class="chart-legend"><span><i style="background:var(--mint)"></i>passed</span><span><i style="background:var(--accent)"></i>failed</span></div>`
      : `<div class="card-pad"><p class="muted" style="margin:0;font-size:13px">No runs recorded yet. Start one and the trend appears here.</p></div>`;

    const sevTotal = Object.values(severity).reduce((sum, value) => sum + Number(value || 0), 0);
    const sevColors = { critical: "var(--crit)", high: "var(--accent)", medium: "var(--amber)", low: "var(--line-strong)" };
    const sevRows = ["critical", "high", "medium", "low"]
      .map((key) => {
        const count = Number(severity[key] || 0);
        const width = sevTotal ? Math.round((count / sevTotal) * 100) : 0;
        return `<div class="sev-row">
          <span style="min-width:62px;text-transform:capitalize">${key}</span>
          <span class="bar-track"><span class="bar-fill" style="width:${width}%;background:${sevColors[key]}"></span></span>
          <b>${count}</b>
        </div>`;
      })
      .join("");

    const failures = overview.failures || [];
    return `
      <section class="hero">
        <div class="hero-grid">
          <div>
            <p class="eyebrow">Testing desk · ${esc(state.meta?.environment || "local")}</p>
            <h1>${esc(first)}, your suite is <em>${stats.pass_rate ? `${stats.pass_rate}% green` : "ready to run"}</em>.</h1>
            <p>Requirements become reviewable test cases. Approved cases run in a real browser.
               Every failure arrives with its console, network trail and a screenshot attached.</p>
            <div class="hero-actions">
              <button class="btn btn-primary" data-new-project>${icon.plus} New project</button>
              <button class="btn" data-sandbox>${icon.bolt} Load sandbox project</button>
            </div>
          </div>
          <div class="hero-side">
            ${engineCard(overview.engine)}
            ${aiCard()}
          </div>
        </div>
        <div class="ticker" aria-hidden="true">
          <div class="ticker-track">
            ${Array(2)
              .fill(
                "<span>only approved cases execute</span><span>deterministic viewport 1366×900</span><span>utc clock</span><span>reduced motion</span><span>evidence-first root cause</span><span>sqlite ledger</span><span>reports embed screenshots</span>"
              )
              .join("")}
          </div>
        </div>
      </section>

      <div class="stat-grid">
        ${statCard({ label: "Pass rate", value: stats.pass_rate, suffix: "%", note: "across every recorded case", fill: Math.max(0.08, stats.pass_rate / 100), chip: `<span class="chip chip-quiet">${stats.runs} runs</span>` })}
        ${statCard({ label: "Approved cases", value: stats.approved, note: `${stats.tests} written · ${stats.drafts} awaiting review`, fill: stats.tests ? stats.approved / stats.tests : 0.08 })}
        ${statCard({ label: "Projects", value: stats.projects, note: stats.projects ? "sites under test" : "no target configured yet", fill: Math.min(1, stats.projects / 4) })}
        ${statCard({ label: "Open defects", value: stats.open_failures, note: "failed results awaiting a fix", fill: Math.min(1, stats.open_failures / 12), chip: stats.open_failures ? `<span class="chip chip-fail">review</span>` : `<span class="chip chip-pass">clear</span>` })}
      </div>

      <div class="dash-grid">
        <div class="card card-corner">
          <div class="card-head"><h2>Run history</h2><span class="eyebrow">last ${trend.length} runs</span></div>
          ${bars}
        </div>
        <div class="card">
          <div class="card-head"><h2>Defect severity</h2><span class="eyebrow">${sevTotal} findings</span></div>
          <div class="sev-legend">${sevRows}</div>
          <div style="padding:0 20px 18px">
            <p class="note-inline">${icon.info} Severity is suggested from evidence, never assumed.</p>
          </div>
        </div>
      </div>

      <div class="dash-grid">
        <div class="card">
          <div class="card-head"><h2>Latest investigations</h2><button class="btn btn-ghost btn-sm" data-refresh>Refresh</button></div>
          ${
            failures.length
              ? `<div class="list">${failures
                  .map(
                    (item) => `<a class="list-row" href="#/runs/${esc(item.run_id)}">
                      <div class="list-row-top">
                        ${severityChip(item.severity)}
                        <span class="list-row-title truncate">${esc(item.title)}</span>
                      </div>
                      <p class="intent" style="font-size:12px;color:var(--muted);margin:0">${esc((item.root_cause || "").slice(0, 150))}</p>
                      <div class="list-row-meta"><span>${esc(item.project_name)}</span><span>${esc(fmtDate(item.created_at))}</span></div>
                    </a>`
                  )
                  .join("")}</div>`
              : `<div class="card-pad"><p class="muted" style="margin:0;font-size:13px">No failures recorded. Either everything is green or nothing has run yet.</p></div>`
          }
        </div>
        <div class="card">
          <div class="card-head"><h2>Recent runs</h2><button class="btn btn-ghost btn-sm" data-new-project>${icon.plus} New</button></div>
          ${
            (overview.recent_runs || []).length
              ? `<div class="list">${overview.recent_runs
                  .map(
                    (run) => `<a class="list-row" href="#/runs/${esc(run.id)}">
                      <div class="list-row-top">
                        ${statusChip(run.status)}
                        <span class="list-row-title truncate">${esc(run.project_name)}</span>
                        <span class="spacer"></span>
                        <span class="mono" style="font-size:11px;color:var(--muted)">${passRate(run)}%</span>
                      </div>
                      <div class="list-row-meta"><span>${run.passed}/${run.total} passed</span><span>${esc(fmtDuration(run.duration_ms))}</span><span>${esc(fmtDate(run.created_at))}</span></div>
                    </a>`
                  )
                  .join("")}</div>`
              : `<div class="card-pad"><p class="muted" style="margin:0;font-size:13px">No runs yet. Open a project and start its suite.</p></div>`
          }
        </div>
      </div>

      ${
        projects.length
          ? ""
          : emptyState({
              mark: "step 01",
              title: "Point QA Sentinel at something",
              text: "Create a project with the URL under test and a short requirements list. Or load the bundled sandbox storefront, which ships with two genuine bugs.",
              action: `<div class="row" style="justify-content:center"><button class="btn btn-primary" data-new-project>${icon.plus} New project</button><button class="btn" data-sandbox>${icon.bolt} Load sandbox</button></div>`,
            })
      }
    `;
  },
  mount(root) {
    root.querySelectorAll("[data-new-project]").forEach((btn) =>
      btn.addEventListener("click", () => projectModal({ onSaved: (project) => navigate(`#/projects/${project.id}`) }))
    );
    root.querySelectorAll("[data-sandbox]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const payload = await api("/demo/sandbox", { method: "POST" });
          toast("Sandbox seeded with two live defects.");
          navigate(`#/projects/${payload.project.id}`);
        } catch (error) {
          toast(error.message, { type: "error", requestId: error.requestId });
          btn.disabled = false;
        }
      })
    );
    root.querySelectorAll("[data-refresh]").forEach((btn) =>
      btn.addEventListener("click", () => navigate("#/dashboard"))
    );
  },
};

/* ---------------------------------------------------------------- projects */
export const Projects = {
  async render() {
    const { projects } = await api("/projects");
    return `
      <div class="page-head">
        <div>
          <p class="eyebrow">Sites under test</p>
          <h1>Projects</h1>
          <p class="sub">Each project holds its own requirements, test suite and run history.</p>
        </div>
        <div class="page-head-actions">
          <button class="btn btn-primary" data-new-project>${icon.plus} New project</button>
        </div>
      </div>
      ${
        projects.length
          ? `<div class="project-grid">${projects
              .map((project) => {
                const run = project.last_run;
                return `<a class="project-card" href="#/projects/${esc(project.id)}">
                  <div class="row" style="justify-content:space-between">
                    <h3 class="truncate">${esc(project.name)}</h3>
                    ${run ? statusChip(run.status) : `<span class="chip chip-quiet">not run</span>`}
                  </div>
                  <div class="url">${esc(project.base_url)}</div>
                  <p class="muted" style="margin:0;font-size:12.5px;min-height:34px">${esc((project.description || "No description yet.").slice(0, 110))}</p>
                  <div class="metrics">
                    <div class="metric"><b>${project.tests.approved}</b><span>approved</span></div>
                    <div class="metric"><b>${project.tests.draft}</b><span>drafts</span></div>
                    <div class="metric"><b>${run ? passRate(run) + "%" : "—"}</b><span>last pass</span></div>
                  </div>
                </a>`;
              })
              .join("")}</div>`
          : emptyState({
              mark: "no targets",
              title: "Nothing under test yet",
              text: "Add the URL of a site you own, paste its requirements, and let the generator draft the first cases.",
              action: `<button class="btn btn-primary" data-new-project>${icon.plus} New project</button>`,
            })
      }`;
  },
  mount(root) {
    root.querySelectorAll("[data-new-project]").forEach((btn) =>
      btn.addEventListener("click", () => projectModal({ onSaved: (project) => navigate(`#/projects/${project.id}`) }))
    );
  },
};

/* ---------------------------------------------------------------- project */
export const Project = {
  data: null,
  tab: "cases",
  async render(route) {
    const id = route.params.id;
    const [projectPayload, testsPayload, runsPayload] = await Promise.all([
      api(`/projects/${id}`),
      api(`/projects/${id}/tests`),
      api(`/projects/${id}/runs`),
    ]);
    this.data = { project: projectPayload.project, tests: testsPayload.tests, runs: runsPayload.runs };
    if (this.currentId !== id) {
      this.tab = "cases";
      this.currentId = id;
    }
    const { project, tests, runs } = this.data;
    const approved = tests.filter((test) => test.status === "approved").length;
    const lastRun = runs[0];

    return `
      <div class="page-head">
        <div style="min-width:0">
          <a href="#/projects" class="eyebrow" style="text-decoration:none">← all projects</a>
          <h1 class="truncate" style="margin-top:4px">${esc(project.name)}</h1>
          <p class="sub mono" style="font-size:11.5px">${esc(project.base_url)}</p>
        </div>
        <div class="page-head-actions">
          <button class="btn" data-edit-project>Edit</button>
          <button class="btn btn-danger btn-sm" data-delete-project>${icon.trash} Delete</button>
          <button class="btn btn-primary" data-start-run ${approved ? "" : "disabled"}>${icon.play} Run suite</button>
        </div>
      </div>

      <div class="split">
        <div>
          <div class="tabs" role="tablist">
            <button class="tab" role="tab" data-tab="cases" aria-selected="${this.tab === "cases"}">Test cases <span class="count">${tests.length}</span></button>
            <button class="tab" role="tab" data-tab="runs" aria-selected="${this.tab === "runs"}">Runs <span class="count">${runs.length}</span></button>
            <button class="tab" role="tab" data-tab="req" aria-selected="${this.tab === "req"}">Requirements</button>
          </div>

          <section data-panel="cases" class="${this.tab === "cases" ? "" : "hide"}">
            <div class="card" style="margin-bottom:16px">
              <div class="card-head">
                <h2>Generate from requirements</h2>
                <span class="eyebrow">${state.meta?.ai?.enabled ? "ai engine" : "rule engine"}</span>
              </div>
              <div class="card-pad" style="display:grid;gap:12px">
                <textarea class="textarea" id="gen-req" rows="4" placeholder="One behaviour per line…">${esc(project.requirements || "")}</textarea>
                <div class="row">
                  <label class="eyebrow" for="gen-count">Cases</label>
                  <select class="select" id="gen-count" style="width:auto">
                    ${[3, 4, 5, 6, 8]
                      .map((n) => `<option value="${n}"${n === 5 ? " selected" : ""}>${n}</option>`)
                      .join("")}
                  </select>
                  <span class="spacer"></span>
                  <button class="btn btn-ghost btn-sm" data-new-test>${icon.plus} Write one manually</button>
                  <button class="btn btn-ink" data-generate>${icon.bolt} Generate</button>
                </div>
                <p class="note-inline">${icon.info} Generated cases arrive as drafts. Nothing executes until you approve it.</p>
              </div>
            </div>

            ${
              tests.length
                ? `<div class="row" style="justify-content:space-between;margin:4px 0 12px">
                    <span class="eyebrow">${tests.length} cases · ${approved} approved</span>
                    <button class="btn btn-ghost btn-sm" data-approve-drafts>Approve all drafts</button>
                  </div>
                  <div class="stack" style="gap:10px">${tests.map(testCardHtml).join("")}</div>`
                : emptyState({
                    mark: "empty suite",
                    title: "No test cases yet",
                    text: "Paste the requirements above and generate a first draft, or write a case by hand.",
                    action: `<button class="btn btn-primary" data-new-test>${icon.plus} Write a test case</button>`,
                  })
            }
          </section>

          <section data-panel="runs" class="${this.tab === "runs" ? "" : "hide"}">
            <div class="card">
              ${
                runs.length
                  ? `<div class="table-wrap"><table class="data">
                      <thead><tr><th>Run</th><th>Status</th><th>Result</th><th>Duration</th><th>When</th></tr></thead>
                      <tbody>${runs
                        .map(
                          (run) => `<tr class="clickable" data-open-run="${esc(run.id)}">
                            <td class="id">${esc(run.id.slice(-8))}</td>
                            <td>${statusChip(run.status)}</td>
                            <td><b>${run.passed}</b>/${run.total} <span class="muted">passed</span></td>
                            <td class="mono">${esc(fmtDuration(run.duration_ms))}</td>
                            <td class="muted">${esc(fmtDate(run.created_at))}</td>
                          </tr>`
                        )
                        .join("")}</tbody></table></div>`
                  : `<div class="card-pad"><p class="muted" style="margin:0;font-size:13px">No runs yet.</p></div>`
              }
            </div>
          </section>

          <section data-panel="req" class="${this.tab === "req" ? "" : "hide"}">
            <div class="card">
              <div class="card-head"><h2>Requirements</h2><button class="btn btn-ghost btn-sm" data-edit-project>Edit</button></div>
              <div class="card-pad">
                <pre class="code-block" style="max-height:none;font-size:12px;white-space:pre-wrap">${esc(project.requirements || "No requirements captured yet.")}</pre>
              </div>
            </div>
          </section>
        </div>

        <aside class="stack" style="gap:14px">
          <div class="card">
            <div class="card-head"><h2>Suite status</h2></div>
            <div class="card-pad" style="display:grid;gap:14px">
              <div class="row" style="justify-content:space-between">
                <span class="eyebrow">approved</span><b class="mono">${approved}/${tests.length}</b>
              </div>
              <div class="row" style="justify-content:space-between">
                <span class="eyebrow">last run</span><span>${lastRun ? statusChip(lastRun.status) : "—"}</span>
              </div>
              ${
                lastRun
                  ? `<div class="row" style="justify-content:space-between">
                      <span class="eyebrow">pass rate</span><b class="mono">${passRate(lastRun)}%</b>
                    </div>`
                  : ""
              }
              <button class="btn btn-primary btn-block" data-start-run ${approved ? "" : "disabled"}>${icon.play} Start run</button>
              ${lastRun ? `<a class="btn btn-ghost btn-block" href="/api/runs/${esc(lastRun.id)}/report?format=html" download>${icon.download} Download last report</a>` : ""}
              <p class="note-inline">${icon.info} ${approved ? "Runs execute approved cases in order." : "Approve at least one case to enable runs."}</p>
            </div>
          </div>
          ${engineCard(state.meta?.engine ? { ready: state.meta.engine.ready, reason: state.meta.engine.reason } : null)}
          ${aiCard()}
        </aside>
      </div>`;
  },
  mount(root) {
    const { project, tests } = this.data;

    root.querySelectorAll("[data-tab]").forEach((button) => {
      button.addEventListener("click", () => {
        this.tab = button.dataset.tab;
        root.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b === button)));
        root.querySelectorAll("[data-panel]").forEach((panel) => {
          panel.classList.toggle("hide", panel.dataset.panel !== this.tab);
        });
      });
    });

    root.querySelectorAll("[data-edit-project]").forEach((btn) =>
      btn.addEventListener("click", () => projectModal({ project, onSaved: () => navigate(`#/projects/${project.id}`) }))
    );

    root.querySelector("[data-delete-project]")?.addEventListener("click", async () => {
      const confirmed = await confirmDialog({
        title: "Delete this project?",
        message: "Its test cases, runs and screenshots are removed with it. This cannot be undone.",
        confirmLabel: "Delete project",
      });
      if (!confirmed) return;
      try {
        await api(`/projects/${project.id}`, { method: "DELETE" });
        toast("Project deleted.");
        navigate("#/projects");
      } catch (error) {
        toast(error.message, { type: "error", requestId: error.requestId });
      }
    });

    root.querySelectorAll("[data-start-run]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.innerHTML = `${icon.play} Starting…`;
        try {
          const payload = await api(`/projects/${project.id}/runs`, { method: "POST" });
          toast("Run queued. Watch it execute.");
          navigate(`#/runs/${payload.run.id}`);
        } catch (error) {
          toast(error.message, { type: "error", requestId: error.requestId });
          btn.disabled = false;
          btn.innerHTML = `${icon.play} Start run`;
        }
      })
    );

    root.querySelector("[data-generate]")?.addEventListener("click", async (event) => {
      const btn = event.currentTarget;
      const requirements = root.querySelector("#gen-req").value.trim();
      if (requirements.length < 10) {
        toast("Add a few requirement lines first.", { type: "error" });
        return;
      }
      btn.disabled = true;
      btn.innerHTML = `${icon.bolt} Working…`;
      try {
        const payload = await api(`/projects/${project.id}/generate`, {
          method: "POST",
          body: { requirements, count: Number(root.querySelector("#gen-count").value) },
        });
        toast(`${plural(payload.tests.length, "case", "cases")} drafted · ${payload.engine} engine`);
        if (payload.note) setTimeout(() => toast(payload.note), 700);
        navigate("#/projects/" + project.id);
      } catch (error) {
        toast(error.message, { type: "error", requestId: error.requestId });
        btn.disabled = false;
        btn.innerHTML = `${icon.bolt} Generate`;
      }
    });

    root.querySelectorAll("[data-new-test]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          await testModal({
            projectId: project.id,
            onSaved: () => navigate("#/projects/" + project.id),
          });
        } catch (error) {
          // Fallback: create a minimal inline modal if testModal fails for any reason
          const { openModal } = await import("./core.js");
          openModal({
            title: "New test case",
            wide: true,
            body: `
              <div class="form-grid">
                <div class="field">
                  <label for="fb-title">Title</label>
                  <input class="input" id="fb-title" placeholder="e.g. Home page loads" />
                </div>
                <div class="field">
                  <label for="fb-expected">Expected outcome</label>
                  <input class="input" id="fb-expected" placeholder="Page renders without errors" />
                </div>
                <div class="field">
                  <label>Steps</label>
                  <div class="step-editor" id="fb-steps">
                    <div class="step-row" data-step>
                      <select class="select act"><option value="goto">navigate</option><option value="click">click</option><option value="fill">type</option><option value="expect_visible">expect visible</option><option value="expect_text">expect text</option></select>
                      <input class="input mono sel" placeholder="selector or /path" />
                      <input class="input mono val" placeholder="value" />
                    </div>
                  </div>
                  <div class="row" style="margin-top:8px">
                    <button class="btn btn-ghost btn-sm" id="fb-add-step">${icon.plus} Add step</button>
                  </div>
                </div>
                <div class="alert hide" id="fb-error" role="alert"></div>
              </div>
            `,
            footer: `<button class="btn btn-ghost" data-close>Cancel</button>
              <button class="btn btn-primary" id="fb-save">Add to suite</button>`,
            onMount: (modalRoot) => {
              const stepsBox = modalRoot.querySelector("#fb-steps");
              modalRoot.querySelector("#fb-add-step")?.addEventListener("click", () => {
                stepsBox.insertAdjacentHTML(
                  "beforeend",
                  `<div class="step-row" data-step>
                    <select class="select act"><option value="goto">navigate</option><option value="click">click</option><option value="fill">type</option><option value="expect_visible">expect visible</option><option value="expect_text">expect text</option></select>
                    <input class="input mono sel" placeholder="selector or /path" />
                    <input class="input mono val" placeholder="value" />
                    <button class="btn btn-ghost btn-sm btn-icon" data-remove-step>${icon.x}</button>
                  </div>`
                );
              });
              stepsBox?.addEventListener("click", (event) => {
                const remove = event.target.closest("[data-remove-step]");
                if (!remove) return;
                if (stepsBox.children.length === 1) return;
                remove.closest("[data-step]").remove();
              });
            },
          });
          const saveBtn = document.querySelector("#fb-save");
          saveBtn?.addEventListener("click", async () => {
            const title = document.querySelector("#fb-title")?.value.trim();
            const steps = [...document.querySelectorAll("#fb-steps [data-step]")].map((row) => ({
              action: row.querySelector(".act")?.value || "goto",
              selector: row.querySelector(".sel")?.value.trim() || "/",
              value: row.querySelector(".val")?.value.trim() || "",
              note: "",
            }));
            if (!title) {
              document.querySelector("#fb-error").className = "alert";
              document.querySelector("#fb-error").textContent = "Give the test case a title.";
              return;
            }
            try {
              await api(`/projects/${project.id}/tests`, {
                method: "POST",
                body: { title, expected: document.querySelector("#fb-expected")?.value.trim() || "", priority: "medium", status: "draft", steps },
              });
              document.querySelector(".modal-backdrop")?.remove();
              navigate("#/projects/" + project.id);
            } catch (err) {
              document.querySelector("#fb-error").className = "alert";
              document.querySelector("#fb-error").textContent = err.message || "Failed to save test case.";
            }
          });
        }
      })
    );

    root.querySelector("[data-approve-drafts]")?.addEventListener("click", async () => {
      const drafts = tests.filter((test) => test.status !== "approved");
      if (!drafts.length) {
        toast("Every case is already approved.");
        return;
      }
      try {
        for (const test of drafts) {
          await api(`/tests/${test.id}/status`, { method: "POST", body: { status: "approved" } });
        }
        toast(`${plural(drafts.length, "draft", "drafts")} approved.`);
        navigate("#/projects/" + project.id);
      } catch (error) {
        toast(error.message, { type: "error", requestId: error.requestId });
      }
    });

    root.querySelectorAll("[data-open-run]").forEach((row) =>
      row.addEventListener("click", () => navigate(`#/runs/${row.dataset.openRun}`))
    );

    root.querySelectorAll("[data-test-action]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const { testAction, testId } = btn.dataset;
        const test = tests.find((item) => item.id === testId);
        try {
          if (testAction === "edit") {
            testModal({ projectId: project.id, test, onSaved: () => navigate("#/projects/" + project.id) });
            return;
          }
          if (testAction === "delete") {
            const confirmed = await confirmDialog({
              title: "Delete test case?",
              message: `“${test.title}” will be removed from the suite.`,
              confirmLabel: "Delete case",
            });
            if (!confirmed) return;
            await api(`/tests/${testId}`, { method: "DELETE" });
            toast("Test case deleted.");
          } else {
            await api(`/tests/${testId}/status`, { method: "POST", body: { status: testAction } });
            toast(`Marked ${testAction}.`);
          }
          navigate("#/projects/" + project.id);
        } catch (error) {
          toast(error.message, { type: "error", requestId: error.requestId });
        }
      });
    });

    root.querySelectorAll("[data-toggle-steps]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const stepsBox = root.querySelector(`[data-steps="${btn.dataset.toggleSteps}"]`);
        if (stepsBox) stepsBox.classList.toggle("hide");
        btn.textContent = stepsBox && stepsBox.classList.contains("hide") ? "Show steps" : "Hide steps";
      });
    });
  },
};

function testCardHtml(test) {
  return `<article class="test-card ${esc(test.status)}">
    <div class="test-card-top">
      <div style="min-width:0;flex:1">
        <div class="row" style="gap:6px;margin-bottom:4px">
          ${statusChip(test.status)}
          <span class="chip chip-quiet">${esc(test.priority)}</span>
          <span class="chip chip-quiet" title="Engine that drafted this case">${esc(test.origin)}</span>
        </div>
        <h3>${esc(test.title)}</h3>
        ${test.expected ? `<p class="intent">Expected: ${esc(test.expected)}</p>` : ""}
      </div>
      <div class="row" style="gap:4px;flex:none">
        ${
          test.status !== "approved"
            ? `<button class="btn btn-ghost btn-sm" data-test-action="approved" data-test-id="${esc(test.id)}" title="Approve">${icon.check}</button>`
            : `<button class="btn btn-ghost btn-sm" data-test-action="draft" data-test-id="${esc(test.id)}" title="Move back to draft">${icon.back}</button>`
        }
        <button class="btn btn-ghost btn-sm" data-test-action="edit" data-test-id="${esc(test.id)}">Edit</button>
        <button class="btn btn-ghost btn-sm btn-icon" data-test-action="delete" data-test-id="${esc(test.id)}" title="Delete">${icon.trash}</button>
      </div>
    </div>
    <button class="btn btn-ghost btn-sm" style="justify-self:start;padding:2px 0;border:0" data-toggle-steps="${esc(test.id)}">Show steps</button>
    <div class="test-steps hide" data-steps="${esc(test.id)}">
      ${test.steps
        .map(
          (step, index) => `<div class="test-step">
            <span class="n">${String(index + 1).padStart(2, "0")}</span>
            <span class="act">${esc(step.action)}</span>
            <span class="sel">${esc(step.selector)}${step.value ? ` <span class="muted">→ ${esc(step.value)}</span>` : ""}</span>
          </div>`
        )
        .join("")}
    </div>
  </article>`;
}

/* -------------------------------------------------------------------- runs */
export const Runs = {
  async render() {
    const { runs } = await api("/runs");
    return `
      <div class="page-head">
        <div>
          <p class="eyebrow">Execution ledger</p>
          <h1>All runs</h1>
          <p class="sub">Every execution, newest first — with pass counts and wall-clock duration.</p>
        </div>
      </div>
      <div class="card">
        ${
          runs.length
            ? `<div class="table-wrap"><table class="data">
                <thead><tr><th>Run</th><th>Project</th><th>Status</th><th>Result</th><th>Duration</th><th>Started</th></tr></thead>
                <tbody>${runs
                  .map(
                    (run) => `<tr class="clickable" data-open-run="${esc(run.id)}">
                      <td class="id">${esc(run.id.slice(-8))}</td>
                      <td>${esc(run.project_name || "—")}</td>
                      <td>${statusChip(run.status)}</td>
                      <td><b>${run.passed}</b>/${run.total}</td>
                      <td class="mono">${esc(fmtDuration(run.duration_ms))}</td>
                      <td class="muted">${esc(fmtDate(run.created_at))}</td>
                    </tr>`
                  )
                  .join("")}</tbody></table></div>`
            : emptyState({ mark: "no executions", title: "No runs recorded", text: "Approve cases in a project, then press Start run." })
        }
      </div>`;
  },
  mount(root) {
    root.querySelectorAll("[data-open-run]").forEach((row) =>
      row.addEventListener("click", () => navigate(`#/runs/${row.dataset.openRun}`))
    );
  },
};

/* --------------------------------------------------------------- run detail */
export const Run = {
  runId: null,
  timer: null,
  open: new Set(),
  async render(route) {
    this.runId = route.params.id;
    const data = await api(`/runs/${this.runId}`);
    this.data = data;
    if (this.activeId !== this.runId) {
      this.open = new Set();
      this.activeId = this.runId;
      const firstFail = (data.results || []).find((result) => result.status !== "passed");
      if (firstFail) this.open.add(firstFail.id);
    }
    return this.body(data);
  },
  body(data) {
    const { run, project, results } = data;
    return `
      <div class="page-head">
        <div style="min-width:0">
          <a href="#/projects/${esc(project.id)}" class="eyebrow" style="text-decoration:none">← ${esc(project.name)}</a>
          <h1 style="margin-top:4px">Run <span class="mono" style="font-size:.62em">${esc(run.id.slice(-10))}</span></h1>
          <p class="sub">${esc(project.base_url)} · started ${esc(fmtDate(run.started_at || run.created_at))}</p>
        </div>
        <div class="page-head-actions">
          <a class="btn" href="/api/runs/${esc(run.id)}/report?format=html" download target="_blank" rel="noopener">${icon.download} HTML report</a>
          <a class="btn" href="/api/runs/${esc(run.id)}/report?format=json" download target="_blank" rel="noopener">JSON</a>
        </div>
      </div>

      <div class="run-head">
        <div><div class="k">Status</div><div class="v">${statusChip(run.status)}</div></div>
        <div><div class="k">Passed</div><div class="v">${run.passed}<small style="font-size:14px;color:var(--muted)">/${run.total}</small></div></div>
        <div><div class="k">Failed</div><div class="v">${run.failed}</div></div>
        <div><div class="k">Errors</div><div class="v">${run.errored}</div></div>
        <div><div class="k">Wall clock</div><div class="v">${esc(fmtDuration(run.duration_ms))}</div></div>
        <div><div class="k">Engine</div><div class="v" style="font-size:14px;font-family:var(--font-mono)">${esc(run.engine)}</div></div>
      </div>

      ${run.note ? `<div class="alert" style="margin-bottom:16px"><span>${esc(run.note)}</span></div>` : ""}
      ${
        run.status === "queued" || run.status === "running"
          ? `<div class="card card-pad" style="margin-bottom:16px">
              <div class="row"><span class="chip chip-warn"><i class="chip-dot"></i>executing</span>
              <span class="muted" style="font-size:13px">Chromium is walking the approved cases. This view refreshes automatically.</span></div>
            </div>`
          : ""
      }

      <div class="stack" style="gap:10px">
        ${
          results.length
            ? results.map((result) => resultHtml(result, run)).join("")
            : `<div class="card card-pad"><p class="muted" style="margin:0">No results recorded for this run yet.</p></div>`
        }
      </div>`;
  },
  mount(root) {
    this.bind(root);
    clearInterval(this.timer);
    const active = this.data?.run?.status;
    if (active === "queued" || active === "running") {
      this.timer = setInterval(async () => {
        try {
          const data = await api(`/runs/${this.runId}`);
          this.data = data;
          const scroll = window.scrollY;
          root.innerHTML = this.body(data);
          this.bind(root);
          window.scrollTo(0, scroll);
          if (!["queued", "running"].includes(data.run.status)) {
            clearInterval(this.timer);
            toast(data.run.failed || data.run.errored ? "Run finished with findings." : "Run finished clean.");
          }
        } catch {
          clearInterval(this.timer);
        }
      }, 1600);
    }
  },
  bind(root) {
    root.querySelectorAll("[data-result]").forEach((head) => {
      head.addEventListener("click", () => {
        const card = head.closest(".result");
        const id = head.dataset.result;
        card.classList.toggle("open");
        if (card.classList.contains("open")) this.open.add(id);
        else this.open.delete(id);
      });
    });
    root.querySelectorAll(".result").forEach((card) => {
      if (this.open.has(card.dataset.id)) card.classList.add("open");
    });
  },
  teardown() {
    clearInterval(this.timer);
    this.timer = null;
  },
};

function resultHtml(result, run) {
  const evidence = result.evidence || {};
  const steps = evidence.steps || [];
  const isPass = result.status === "passed";
  return `<article class="result ${isPass ? "" : ""}" data-id="${esc(result.id)}">
    <button class="result-head" data-result="${esc(result.id)}" aria-expanded="false">
      <span class="chev">${icon.chev}</span>
      ${statusChip(result.status)}
      <span class="grow truncate" style="font-weight:600">${esc(result.title)}</span>
      ${!isPass && result.severity ? severityChip(result.severity) : ""}
      <span class="mono muted" style="font-size:11px">${esc(fmtDuration(result.duration_ms))}</span>
    </button>
    <div class="result-body">
      ${
        isPass
          ? `<p class="note-inline" style="margin:12px 0">${icon.check} All ${steps.length} approved steps completed and assertions held.</p>
             ${
               steps.length
                 ? `<table class="steps-table">${steps
                     .map(
                       (step) => `<tr><td>${step.index}</td><td>${esc(step.action)}</td><td>${esc(step.detail)}</td><td>${esc(fmtDuration(step.ms))}</td></tr>`
                     )
                     .join("")}</table>`
                 : ""
             }`
          : `<div class="alert" style="margin-top:12px"><span class="mono" style="font-size:11.5px">${esc(result.error_message || "No error message captured.")}</span></div>
             ${
               result.root_cause
                 ? `<div class="cause">
                     <h4>Likely root cause · evidence based</h4>
                     <p>${esc(result.root_cause)}</p>
                     ${
                       (evidence.console || []).length || (evidence.network || []).length
                         ? `<ul>${(evidence.console || [])
                             .slice(0, 2)
                             .map((c) => `<li>console ${esc(c.type)}: ${esc(String(c.text).slice(0, 140))}</li>`)
                             .join("")}${(evidence.network || [])
                             .slice(0, 2)
                             .map((n) => `<li>HTTP ${esc(n.status)} ${esc(n.method)} ${esc(String(n.url).slice(0, 110))}</li>`)
                             .join("")}</ul>`
                         : ""
                     }
                   </div>`
                 : ""
             }
             <div class="evidence-grid">
               <div class="evidence-block">
                 <h4>Step log</h4>
                 ${
                   steps.length
                     ? `<table class="steps-table">${steps
                         .map(
                           (step) => `<tr class="${step.status === "failed" ? "fail" : ""}">
                             <td>${step.index}</td><td>${esc(step.action)}</td>
                             <td>${esc(step.detail)}</td><td>${esc(fmtDuration(step.ms))}</td>
                           </tr>`
                         )
                         .join("")}</table>`
                     : `<p class="muted" style="font-size:12.5px">No steps executed.</p>`
                 }
                 ${
                   evidence.console?.length
                     ? `<h4>Console</h4><div class="code-block">${esc(
                         evidence.console.map((c) => `[${c.type}] ${String(c.text).slice(0, 300)}`).join("\n")
                       )}</div>`
                     : ""
                 }
                 ${
                   evidence.network?.length
                     ? `<h4>Network ≥ 400</h4><div class="code-block">${esc(
                         evidence.network.map((n) => `${n.status} ${n.method} ${String(n.url).slice(0, 160)}`).join("\n")
                       )}</div>`
                     : ""
                 }
                 ${
                   evidence.failed_requests?.length
                     ? `<h4>Failed requests</h4><div class="code-block">${esc(
                         evidence.failed_requests
                           .map((n) => `${n.failure} · ${n.method} ${String(n.url).slice(0, 150)}`)
                           .join("\n")
                       )}</div>`
                     : ""
                 }
               </div>
               <div class="evidence-block">
                 ${
                   result.screenshot
                     ? `<figure class="shot">
                         <img src="/api/runs/${esc(run.id)}/screenshot/${esc(result.id)}" alt="Screenshot captured when ${esc(result.title)} failed" loading="lazy" />
                         <figcaption>captured at failure · ${esc(evidence.page_title || "no title")}</figcaption>
                       </figure>`
                     : `<p class="muted" style="font-size:12.5px">No screenshot captured.</p>`
                 }
                 ${
                   evidence.final_url
                     ? `<h4>Final URL</h4><div class="code-block">${esc(evidence.final_url)}</div>`
                     : ""
                 }
                 ${
                   result.traceback
                     ? `<h4>Runner traceback</h4><div class="code-block">${esc(result.traceback)}</div>`
                     : ""
                 }
               </div>
             </div>`
      }
    </div>
  </article>`;
}

/* ---------------------------------------------------------------- activity */
export const Activity = {
  tab: "audit",
  async render() {
    const data = await api("/activity");
    this.data = data;
    return `
      <div class="page-head">
        <div>
          <p class="eyebrow">Trackbacks</p>
          <h1>Activity</h1>
          <p class="sub">An append-only record of what happened in your workspace, plus every unhandled error with its request id.</p>
        </div>
      </div>
      <div class="tabs" role="tablist">
        <button class="tab" data-atab="audit" aria-selected="${this.tab === "audit"}">Audit trail <span class="count">${data.audit.length}</span></button>
        <button class="tab" data-atab="errors" aria-selected="${this.tab === "errors"}">Error log <span class="count">${data.errors.length}</span></button>
      </div>
      <section data-apanel="audit" class="${this.tab === "audit" ? "" : "hide"}">
        <div class="card">
          ${
            data.audit.length
              ? `<div class="list">${data.audit
                  .map(
                    (entry) => `<div class="list-row">
                      <div class="list-row-top">
                        <span class="mono" style="font-size:11px;color:var(--accent)">${esc(entry.action)}</span>
                        <span class="list-row-title grow truncate">${esc(entry.detail || entry.entity_type || "")}</span>
                        <span class="mono muted" style="font-size:10px">${esc(entry.request_id || "")}</span>
                      </div>
                      <div class="list-row-meta">
                        <span>${esc(fmtDate(entry.created_at))}</span>
                        ${entry.entity_id ? `<span class="mono">${esc(entry.entity_id)}</span>` : ""}
                        ${entry.ip ? `<span>${esc(entry.ip)}</span>` : ""}
                      </div>
                    </div>`
                  )
                  .join("")}</div>`
              : `<div class="card-pad"><p class="muted" style="margin:0">No activity recorded yet.</p></div>`
          }
        </div>
      </section>
      <section data-apanel="errors" class="${this.tab === "errors" ? "" : "hide"}">
        <div class="card">
          ${
            data.errors.length
              ? `<div class="list">${data.errors
                  .map(
                    (entry) => `<div class="list-row clickable" data-error-id="${esc(entry.id)}">
                      <div class="list-row-top">
                        <span class="chip chip-err">${esc(entry.status)}</span>
                        <span class="list-row-title grow truncate mono" style="font-size:12px">${esc(entry.method)} ${esc(entry.path)}</span>
                        <span class="mono muted" style="font-size:10px">${esc(entry.request_id)}</span>
                      </div>
                      <div class="list-row-meta"><span>${esc(String(entry.message).slice(0, 120))}</span><span>${esc(fmtDate(entry.created_at))}</span></div>
                    </div>`
                  )
                  .join("")}</div>`
              : `<div class="card-pad"><p class="muted" style="margin:0">No server errors have been captured. That is the good news.</p></div>`
          }
        </div>
      </section>`;
  },
  mount(root) {
    root.querySelectorAll("[data-atab]").forEach((btn) =>
      btn.addEventListener("click", () => {
        this.tab = btn.dataset.atab;
        root.querySelectorAll("[data-atab]").forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
        root.querySelectorAll("[data-apanel]").forEach((panel) =>
          panel.classList.toggle("hide", panel.dataset.apanel !== this.tab)
        );
      })
    );
    root.querySelectorAll("[data-error-id]").forEach((row) =>
      row.addEventListener("click", async () => {
        try {
          const { error } = await api(`/activity/errors/${row.dataset.errorId}`);
          const { openModal } = await import("./core.js");
          openModal({
            title: `${error.method} ${error.path} → ${error.status}`,
            wide: true,
            body: `<div class="kv"><dt>request</dt><dd class="mono">${esc(error.request_id)}</dd>
              <dt>when</dt><dd>${esc(fmtDate(error.created_at))}</dd>
              <dt>message</dt><dd>${esc(error.message)}</dd></div>
              <h4 class="eyebrow" style="margin-top:16px">Traceback</h4>
              <div class="code-block" style="max-height:340px">${esc(error.traceback || "No traceback stored.")}</div>`,
            footer: `<button class="btn btn-ghost" data-close>Close</button>`,
          });
        } catch (error) {
          toast(error.message, { type: "error", requestId: error.requestId });
        }
      })
    );
  },
};

/* ----------------------------------------------------------------- account */
export const Account = {
  async render() {
    const user = state.user || {};
    const meta = state.meta || {};
    const engine = meta.engine || {};
    return `
      <div class="page-head">
        <div>
          <p class="eyebrow">Your seat</p>
          <h1>Account</h1>
          <p class="sub">Identity, credentials and the services this workspace depends on.</p>
        </div>
      </div>
      <div class="split">
        <div class="stack">
          <div class="card">
            <div class="card-head"><h2>Profile</h2><span class="eyebrow">${esc(user.provider || "password")}</span></div>
            <div class="card-pad">
              <form class="form-grid" id="profile-form">
                <div class="field"><label for="a-name">Name</label><input class="input" id="a-name" value="${esc(user.name || "")}" /></div>
                <div class="form-grid two">
                  <div class="field"><label for="a-email">Email</label><input class="input" id="a-email" type="email" value="${esc(user.email || "")}" placeholder="not set" /></div>
                  <div class="field"><label for="a-phone">Phone</label><input class="input" id="a-phone" type="tel" value="${esc(user.phone || "")}" placeholder="not set" /></div>
                </div>
                <p class="hint">Either identifier can sign you in. Clear a field to remove it.</p>
                <div class="row"><button class="btn btn-primary" type="submit">Save profile</button></div>
                <div class="alert hide" id="a-error"></div>
              </form>
            </div>
          </div>

          <div class="card">
            <div class="card-head"><h2>Password</h2></div>
            <div class="card-pad">
              <form class="form-grid two" id="pw-form">
                <div class="field"><label for="a-current">Current password</label><input class="input" id="a-current" type="password" autocomplete="current-password" /></div>
                <div class="field"><label for="a-new">New password</label><input class="input" id="a-new" type="password" autocomplete="new-password" /></div>
                <div class="row" style="grid-column:1/-1"><button class="btn" type="submit">Update password</button></div>
              </form>
            </div>
          </div>

          <div class="card">
            <div class="card-head"><h2>Appearance</h2></div>
            <div class="card-pad" style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
              <span class="muted" style="font-size:13px">Theme follows your system until you choose one.</span>
              <span class="spacer"></span>
              <button class="btn btn-sm" data-set-theme="light">Light</button>
              <button class="btn btn-sm" data-set-theme="dark">Dark</button>
            </div>
          </div>
        </div>

        <aside class="stack">
          <div class="card">
            <div class="card-head"><h2>Workspace</h2></div>
            <div class="card-pad">
              <dl class="kv">
                <dt>member</dt><dd>${esc(fmtDate(user.created_at, false))}</dd>
                <dt>last seen</dt><dd>${esc(fmtDate(user.last_login_at))}</dd>
                <dt>sign-in</dt><dd>${esc(user.provider || "password")}</dd>
                <dt>database</dt><dd class="mono">SQLite · WAL</dd>
                <dt>version</dt><dd class="mono">${esc(meta.version || "1.0.0")}</dd>
              </dl>
            </div>
          </div>
          ${engineCard(engine)}
          ${aiCard()}
          <div class="card">
            <div class="card-head"><h2>Session</h2></div>
            <div class="card-pad stack" style="gap:10px">
              <p class="muted" style="margin:0;font-size:12.5px">Signing out clears the session token from this browser and revokes it server-side.</p>
              <button class="btn btn-danger" data-sign-out>Sign out</button>
            </div>
          </div>
        </aside>
      </div>`;
  },
  mount(root, helpers) {
    root.querySelector("#profile-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const errorBox = root.querySelector("#a-error");
      errorBox.className = "alert hide";
      try {
        const payload = await api("/auth/profile", {
          method: "PUT",
          body: {
            name: root.querySelector("#a-name").value.trim(),
            email: root.querySelector("#a-email").value.trim(),
            phone: root.querySelector("#a-phone").value.trim(),
          },
        });
        const { setUser } = await import("./core.js");
        setUser(payload.user);
        toast("Profile saved.");
      } catch (error) {
        errorBox.className = "alert";
        errorBox.textContent = error.message;
      }
    });

    root.querySelector("#pw-form")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await api("/auth/profile", {
          method: "PUT",
          body: {
            current_password: root.querySelector("#a-current").value,
            new_password: root.querySelector("#a-new").value,
          },
        });
        root.querySelector("#a-current").value = "";
        root.querySelector("#a-new").value = "";
        toast("Password updated.");
      } catch (error) {
        toast(error.message, { type: "error", requestId: error.requestId });
      }
    });

    root.querySelectorAll("[data-set-theme]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const { applyTheme } = await import("./core.js");
        applyTheme(btn.dataset.setTheme);
      })
    );

    root.querySelector("[data-sign-out]")?.addEventListener("click", () => helpers?.signOut?.());
  },
};
