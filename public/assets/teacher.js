// Teacher dashboard (teacher.html).
// A teacher makes classes, shares a join code, sees each student's progress
// and can turn on hint mode for the whole class. All of it lives in backend/classes.py.
import * as api from "./api.js?v=19";

const $ = (sel, root = document) => root.querySelector(sel);

const page = { classes: [], current: null };

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function toast(message, type = "") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), 3500);
}

function backToLogin() {
  api.clearLogin();
  location.href = "/login.html";
}

// "5 min ago", "3 h ago", "2 days ago" from Unix seconds
function ago(seconds) {
  if (!seconds) return "never";
  const mins = Math.round((Date.now() / 1000 - seconds) / 60);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 48 * 60) return `${Math.round(mins / 60)} h ago`;
  return `${Math.round(mins / 1440)} days ago`;
}

const dash = (v, unit = "") => (v === null || v === undefined ? "–" : `${v}${unit}`);

/* ---------- Class list (tabs) ---------- */

function renderTabs() {
  $("#no-classes").hidden = page.classes.length > 0;
  $("#klass").hidden = !page.current;
  $("#class-tabs").innerHTML = page.classes.map((c) => `
    <button type="button" role="tab" class="child-tab" data-class="${c.id}" aria-selected="${c.id === page.current?.id}">
      <strong>${escapeHtml(c.name)}</strong>
      <span class="small muted">${c.students} student${c.students === 1 ? "" : "s"} · code ${escapeHtml(c.code)}${c.hint_mode ? " · hint mode" : ""}</span>
    </button>`).join("");
}

async function loadClasses(selectId) {
  try {
    page.classes = await api.teacherClasses();
  } catch (err) {
    if (err.status === 401 || err.status === 403) return backToLogin();
    return toast(err.message, "error");
  }
  const pick = page.classes.find((c) => c.id === selectId) || page.classes[0];
  page.current = null;
  renderTabs();
  if (pick) await openClass(pick.id);
}

/* ---------- One class ---------- */

function renderClass(k) {
  page.current = k;
  const summary = page.classes.find((c) => c.id === k.id);
  if (summary) Object.assign(summary, { name: k.name, code: k.code, hint_mode: k.hint_mode, students: k.students });
  renderTabs();
  $("#k-name").textContent = k.name;
  $("#k-code").textContent = k.code;
  $("#k-hint").checked = k.hint_mode;
  $("#k-mode-badge").textContent = k.hint_mode ? "Hint mode on" : "Full answers";
  $("#k-mode-badge").className = `badge ${k.hint_mode ? "badge-warn" : "badge-success"}`;

  $("#k-students").textContent = k.students;
  $("#k-active").textContent = `${k.active_week} active this week`;
  $("#k-questions").textContent = k.questions_week;
  $("#k-avg").textContent = dash(k.quiz_average, "%");

  $("#k-hard").innerHTML = k.hard_topics.length
    ? k.hard_topics.map((t) => `<li><span class="q">${escapeHtml(t.topic)}</span>
        <span class="muted small">Average ${t.average}% · ${t.quizzes} quiz${t.quizzes === 1 ? "" : "zes"} by ${t.students} student${t.students === 1 ? "" : "s"}</span></li>`).join("")
    : `<li><span class="muted small">No hard topics yet. They appear here once students take quizzes in Study.</span></li>`;

  const most = Math.max(1, ...Object.values(k.by_subject));
  $("#k-subjects").innerHTML = Object.entries(k.by_subject).map(([name, n]) => `
    <li><span class="small">${escapeHtml(name)}</span><span class="small muted">${n}</span>
      <div class="progress" aria-hidden="true"><span style="width:${Math.round((n / most) * 100)}%"></span></div></li>`).join("");

  $("#k-table").innerHTML = k.students_list.length
    ? k.students_list.map((s) => `<tr>
        <th scope="row"><strong>${escapeHtml(s.name)}</strong><span class="muted small">${escapeHtml(s.email)}</span></th>
        <td>${s.questions_week}</td><td>${s.hints_week}</td><td>${s.quizzes_week}</td>
        <td class="${s.quiz_average !== null && s.quiz_average < 60 ? "low" : ""}">${dash(s.quiz_average, "%")}</td>
        <td>${s.cards_week}</td><td>${dash(s.roadmap_percent, "%")}</td><td>${ago(s.last_active)}</td>
        <td><button type="button" class="btn btn-ghost btn-sm" data-remove="${s.id}" data-name="${escapeHtml(s.name)}">Remove</button></td>
      </tr>`).join("")
    : `<tr><td colspan="9" class="muted small">No students yet. Share the join code ${escapeHtml(k.code)} with your class.</td></tr>`;
}

async function openClass(id) {
  try {
    renderClass(await api.classDetails(id));
  } catch (err) {
    if (err.status === 401 || err.status === 403) return backToLogin();
    toast(err.message, "error");
  }
}

/* ---------- Start ---------- */

function init() {
  if (!api.getToken()) return backToLogin();
  const user = api.getUser();
  if (user?.role !== "teacher") return location.replace(user?.role === "parent" ? "/parent.html" : "/app.html");
  $("#teacher-name").textContent = user.name;

  $("#logout").addEventListener("click", async () => {
    await api.logout();
    location.href = "/login.html";
  });

  $("#class-tabs").addEventListener("click", (e) => {
    const tab = e.target.closest("[data-class]");
    if (tab) openClass(Number(tab.dataset.class));
  });

  $("#class-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("#class-name").value.trim();
    if (!name) return $("#class-name").focus();
    $("#class-submit").disabled = true;
    try {
      const k = await api.createClass(name);
      $("#class-name").value = "";
      toast(`Class made. Its join code is ${k.code}.`);
      await loadClasses(k.id);
    } catch (err) {
      if (err.status === 401) return backToLogin();
      toast(err.message, "error");
    } finally {
      $("#class-submit").disabled = false;
    }
  });

  $("#k-hint").addEventListener("change", async (e) => {
    const k = page.current;
    if (!k) return;
    try {
      await api.setClassHintMode(k.id, e.target.checked);
      toast(e.target.checked ? "Hint mode is on for this class." : "Hint mode is off. Students get full answers again.");
      renderClass({ ...k, hint_mode: e.target.checked });
    } catch (err) {
      toast(err.message, "error");
      e.target.checked = k.hint_mode;
    }
  });

  $("#k-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(page.current.code);
      toast("Code copied.");
    } catch (e) {
      toast("Couldn't copy. Please select the code and copy it yourself.");
    }
  });

  $("#k-new-code").addEventListener("click", async () => {
    const k = page.current;
    if (!k || !confirm("Make a new join code? The old code stops working. Students already in the class stay.")) return;
    try {
      const { code } = await api.newClassCode(k.id);
      renderClass({ ...k, code });
      toast(`The new code is ${code}.`);
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("#k-table").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-remove]");
    const k = page.current;
    if (!b || !k || !confirm(`Remove ${b.dataset.name} from ${k.name}?`)) return;
    try {
      await api.removeFromClass(k.id, b.dataset.remove);
      await openClass(k.id);
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("#k-delete").addEventListener("click", async () => {
    const k = page.current;
    if (!k || !confirm(`Delete ${k.name}? Students are taken out of the class (their own work is kept).`)) return;
    try {
      await api.deleteClass(k.id);
      await loadClasses();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  loadClasses();
}

init();
