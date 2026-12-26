/* QA Sentinel — project and test-case forms. */

import { api, esc, icon, openModal, toast } from "./core.js";

const ACTIONS = [
  ["goto", "navigate"],
  ["click", "click"],
  ["fill", "type"],
  ["press", "key press"],
  ["expect_visible", "expect visible"],
  ["expect_text", "expect text"],
  ["expect_url", "expect url"],
  ["wait", "wait"],
];

export function projectModal({ project = null, onSaved }) {
  const editing = Boolean(project);
  const modal = openModal({
    title: editing ? "Edit project" : "New project under test",
    body: `
      <form class="form-grid" id="project-form" novalidate>
        <div class="field">
          <label for="p-name">Project name</label>
          <input class="input" id="p-name" placeholder="Storefront checkout" value="${esc(project?.name || "")}" required />
        </div>
        <div class="field">
          <label for="p-url">Base URL</label>
          <input class="input mono" id="p-url" placeholder="https://staging.example.com" value="${esc(project?.base_url || "")}" required />
          <p class="hint">Playwright navigates here. Relative steps resolve against this URL.</p>
        </div>
        <div class="field">
          <label for="p-desc">What is it (optional)</label>
          <input class="input" id="p-desc" placeholder="Marketing site for the autumn launch" value="${esc(project?.description || "")}" />
        </div>
        <div class="field">
          <label for="p-req">Requirements — one behaviour per line</label>
          <textarea class="textarea" id="p-req" placeholder="The home page renders its hero headline.
Signing in with invalid details shows an inline error.
Searching for a product returns result cards.">${esc(project?.requirements || "")}</textarea>
          <p class="hint">Test generation reads this. One behaviour per line gives the cleanest cases.</p>
        </div>
        <div class="alert hide" id="p-error" role="alert"></div>
      </form>`,
    footer: `<button class="btn btn-ghost" data-close>Cancel</button>
      <button class="btn btn-primary" id="p-save">${editing ? "Save changes" : "Create project"}</button>`,
  });

  const form = modal.root.querySelector("#project-form");
  const errorBox = modal.root.querySelector("#p-error");
  const save = modal.root.querySelector("#p-save");

  form.addEventListener("submit", (event) => event.preventDefault());
  save.addEventListener("click", async () => {
    errorBox.className = "alert hide";
    save.disabled = true;
    const body = {
      name: modal.root.querySelector("#p-name").value.trim(),
      base_url: modal.root.querySelector("#p-url").value.trim(),
      description: modal.root.querySelector("#p-desc").value.trim(),
      requirements: modal.root.querySelector("#p-req").value.trim(),
    };
    try {
      if (!body.name || body.name.length < 2) throw new Error("Give the project a name.");
      if (!body.base_url) throw new Error("Add the site URL to test.");
      const payload = editing
        ? await api(`/projects/${project.id}`, { method: "PUT", body })
        : await api("/projects", { method: "POST", body });
      toast(editing ? "Project updated." : "Project created. Generate test cases next.");
      modal.close();
      onSaved?.(payload.project);
    } catch (error) {
      errorBox.className = "alert";
      errorBox.textContent = error.message;
      save.disabled = false;
    }
  });
}

function stepRow(step, index) {
  const action = step?.action || "goto";
  return `<div class="step-row" data-step>
    <select class="select act" aria-label="Step ${index + 1} action">
      ${ACTIONS.map(
        ([value, label]) => `<option value="${value}"${value === action ? " selected" : ""}>${label}</option>`
      ).join("")}
    </select>
    <input class="input mono sel" aria-label="Step ${index + 1} selector" placeholder="selector or /path"
           value="${esc(step?.selector || "")}" />
    <input class="input mono val value-cell" aria-label="Step ${index + 1} value" placeholder="value"
           value="${esc(step?.value || "")}" />
    <button class="btn btn-ghost btn-sm btn-icon" data-remove-step aria-label="Remove step">${icon.x}</button>
  </div>`;
}

export function testModal({ projectId, test = null, onSaved }) {
  const editing = Boolean(test);
  const steps = test?.steps?.length ? test.steps : [{ action: "goto", selector: "/", value: "" }];
  const modal = openModal({
    title: editing ? "Edit test case" : "New test case",
    wide: true,
    body: `
      <div class="form-grid">
        <div class="field">
          <label for="t-title">Title</label>
          <input class="input" id="t-title" value="${esc(test?.title || "")}" placeholder="Checkout accepts a saved card" />
        </div>
        <div class="form-grid two">
          <div class="field">
            <label for="t-priority">Priority</label>
            <select class="select" id="t-priority">
              ${["low", "medium", "high", "critical"]
                .map((p) => `<option value="${p}"${(test?.priority || "medium") === p ? " selected" : ""}>${p}</option>`)
                .join("")}
            </select>
          </div>
          <div class="field">
            <label for="t-expected">Expected outcome</label>
            <input class="input" id="t-expected" value="${esc(test?.expected || "")}" placeholder="Order confirmation is shown" />
          </div>
        </div>
        <div class="field">
          <label for="t-intent">Intent</label>
          <input class="input" id="t-intent" value="${esc(test?.intent || "")}" placeholder="Why this case exists" />
        </div>
        <div class="field">
          <label>Steps</label>
          <div class="step-editor" id="steps">${steps.map(stepRow).join("")}</div>
          <div class="row" style="margin-top:8px">
            <button class="btn btn-ghost btn-sm" id="add-step">${icon.plus} Add step</button>
            <span class="hint" style="margin-left:auto">Approved cases run in order. Selectors are CSS.</span>
          </div>
        </div>
        <div class="alert hide" id="t-error" role="alert"></div>
      </div>`,
    footer: `<button class="btn btn-ghost" data-close>Cancel</button>
      <button class="btn btn-primary" id="t-save">${editing ? "Save case" : "Add to suite"}</button>`,
  });

  const stepsBox = modal.root.querySelector("#steps");
  const errorBox = modal.root.querySelector("#t-error");

  const renumber = () => {
    stepsBox.querySelectorAll("[data-step]").forEach((row, index) => {
      row.querySelector(".sel").setAttribute("aria-label", `Step ${index + 1} selector`);
      row.querySelector(".act").setAttribute("aria-label", `Step ${index + 1} action`);
    });
  };

  modal.root.querySelector("#add-step").addEventListener("click", () => {
    stepsBox.insertAdjacentHTML("beforeend", stepRow({ action: "click", selector: "", value: "" }, stepsBox.children.length));
    renumber();
  });

  stepsBox.addEventListener("click", (event) => {
    const remove = event.target.closest("[data-remove-step]");
    if (!remove) return;
    if (stepsBox.children.length === 1) {
      toast("Keep at least one step.", { type: "error" });
      return;
    }
    remove.closest("[data-step]").remove();
    renumber();
  });

  modal.root.querySelector("#t-save").addEventListener("click", async () => {
    errorBox.className = "alert hide";
    const save = modal.root.querySelector("#t-save");
    const collected = [...stepsBox.querySelectorAll("[data-step]")].map((row) => ({
      action: row.querySelector(".act").value,
      selector: row.querySelector(".sel").value.trim(),
      value: row.querySelector(".val").value.trim(),
      note: "",
    }));
    const body = {
      title: modal.root.querySelector("#t-title").value.trim(),
      intent: modal.root.querySelector("#t-intent").value.trim(),
      expected: modal.root.querySelector("#t-expected").value.trim(),
      priority: modal.root.querySelector("#t-priority").value,
      status: test?.status || "draft",
      steps: collected,
    };
    try {
      if (body.title.length < 3) throw new Error("Give the test case a title.");
      if (!collected.length) throw new Error("Add at least one step.");
      save.disabled = true;
      if (editing) {
        await api(`/tests/${test.id}`, { method: "PUT", body });
      } else {
        await api(`/projects/${projectId}/tests`, { method: "POST", body });
      }
      toast(editing ? "Test case saved." : "Test case added as a draft.");
      modal.close();
      onSaved?.();
    } catch (error) {
      errorBox.className = "alert";
      errorBox.textContent = error.message;
      save.disabled = false;
    }
  });
}
