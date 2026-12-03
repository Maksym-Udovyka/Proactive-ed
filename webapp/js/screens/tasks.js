/* Завдання: загальний список, список плану й форма.
   Особисті завдання (без плану) бачить лише автор; у чужих планах лише перегляд. */

import { planning, progress } from "../api.js";
import {
    MINUTES_ERROR, TASK_STATUS_LABELS, escapeHtml, formatDateTime, formatDuration,
    formatEventDate, parseMinutes
} from "../format.js";
import {
    ICONS, back, beginScreen, confirmDialog, emptyHtml, friendlyError, go, haptic,
    isCurrent, keepScroll, render, setBusy, setFab, setTitle, showError, showLoading, showToast
} from "../ui.js";
import { bindChecks, checkRow } from "../checks.js";

/* ---------- Списки ---------- */

function taskItem(task) {
    return `<a class="item${task.status === "done" ? " item-done" : ""}" href="#/task/${task.task_id}">
        <div class="item-body">
            <span class="item-title">${escapeHtml(task.title)}</span>
            <span class="chip">${escapeHtml(TASK_STATUS_LABELS[task.status] || task.status)}</span>
            ${task.due_date ? `<span class="item-meta">Термін: ${escapeHtml(formatEventDate(task.due_date))}</span>` : ""}
            ${task.status === "done" && task.actual_minutes ? `<span class="item-meta">Витрачено: ${escapeHtml(formatDuration(task.actual_minutes))}</span>` : ""}
        </div>
    </a>`;
}

/* Виконані завдання йдуть униз, порядок решти зберігається */
function tasksHtml(tasks, canEdit) {
    const sorted = tasks.filter(function (t) { return t.status !== "done"; })
        .concat(tasks.filter(function (t) { return t.status === "done"; }));
    return '<div class="day-items">' + sorted.map(function (task) {
        return checkRow(taskItem(task), {
            kind: "task", id: task.task_id, title: task.title,
            done: task.status === "done", disabled: !canEdit
        });
    }).join("") + "</div>";
}

/* Дотик по кружку: «Виконано» ↔ «Не розпочато» */
function bindTaskChecks(screen, tasks, redraw) {
    bindChecks(async function (kind, id, wasDone) {
        try {
            const updated = await progress.updateTask(id, { status: wasDone ? "not_started" : "done" });
            const task = tasks.find(function (t) { return t.task_id === id; });
            if (task) task.status = updated.status;
            haptic("success");
            if (isCurrent(screen)) keepScroll(redraw);
        } catch (error) {
            haptic("error");
            if (isCurrent(screen)) showToast(friendlyError(error));
        }
    });
}

export async function showAllTasks() {
    const screen = beginScreen();
    setTitle("Завдання");
    showLoading();

    let data;
    try {
        data = await progress.allTasks();
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), showAllTasks);
        return;
    }
    if (!isCurrent(screen)) return;

    const add = function () { go("#/task/new"); };
    const plans = data.plans.filter(function (plan) { return plan.tasks.length; });
    const all = plans.reduce(function (list, plan) { return list.concat(plan.tasks); }, data.personal.slice());

    function draw() {
        const personal = data.personal.length
            ? '<h3 class="section-title">Особисті</h3>' + tasksHtml(data.personal, true)
            : "";
        render(personal + plans.map(function (plan) {
            return `<h3 class="section-title"><a class="section-link" href="#/plan/${plan.plan_id}/tasks">${escapeHtml(plan.title)} ›</a></h3>` +
                tasksHtml(plan.tasks, plan.role === "owner");
        }).join(""));
        bindTaskChecks(screen, all, draw);
    }

    if (all.length === 0) {
        render(emptyHtml(ICONS.plans, "Завдань немає",
            "Додайте особисте завдання або завдання до плану.", "Додати завдання"));
        document.getElementById("emptyAction").addEventListener("click", add);
    } else {
        draw();
    }
    setFab(add, "Додати завдання");
}

export async function showTasks(params) {
    const screen = beginScreen();
    setTitle("Завдання");
    showLoading();

    let plan;
    let tasks;
    try {
        [plan, tasks] = await Promise.all([
            planning.getPlan(params.planId),
            progress.listTasks(params.planId)
        ]);
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showTasks(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    const owner = plan.role === "owner";
    const add = function () { go("#/plan/" + params.planId + "/task/new"); };

    function draw() {
        render(tasksHtml(tasks, owner));
        bindTaskChecks(screen, tasks, draw);
    }

    if (tasks.length === 0) {
        render(emptyHtml(ICONS.plans, "Завдань немає",
            owner ? "Додайте перше навчальне завдання." : "Власник плану ще нічого не додав.",
            owner ? "Додати завдання" : ""));
        if (owner) document.getElementById("emptyAction").addEventListener("click", add);
    } else {
        draw();
    }
    if (owner) setFab(add, "Додати завдання");
}

/* ---------- Форма й перегляд ---------- */

function optionsHtml(items, selected) {
    return items.map(function (item) {
        return `<option value="${escapeHtml(item[0])}"${String(item[0]) === String(selected) ? " selected" : ""}>${escapeHtml(item[1])}</option>`;
    }).join("");
}

function sessionOptions(sessions, selected) {
    const items = [["", "Без заняття"]].concat(sessions.map(function (session) {
        return [session.study_session_id, session.title + " (" + formatDateTime(session.start_time) + ")"];
    }));
    const missing = selected && !sessions.some(function (s) { return s.study_session_id === selected; });
    if (missing) items.push([selected, "Видалене заняття"]);
    return optionsHtml(items, selected || "");
}

function historyHtml(history) {
    if (!history.length) return "";
    const rows = history.map(function (row) {
        const next = TASK_STATUS_LABELS[row.new_status] || row.new_status;
        const text = row.old_status
            ? (TASK_STATUS_LABELS[row.old_status] || row.old_status) + " → " + next
            : "Створено: " + next;
        return `<div class="item"><div class="item-body">
            <span class="item-title">${escapeHtml(text)}</span>
            <span class="item-meta">${escapeHtml(formatDateTime(row.changed_at))}</span>
        </div></div>`;
    }).join("");
    return '<h3 class="section-title">Історія статусів</h3><div class="day-items">' + rows + "</div>";
}

function planField(plans) {
    const items = [["", "Без плану (особисте)"]].concat(plans.map(function (plan) {
        return [plan.plan_id, plan.title];
    }));
    return `<label class="field-label" for="tPlan">План</label>
        <select class="field-input" id="tPlan">${optionsHtml(items, "")}</select>`;
}

/* ownPlans не null лише для форми з загального списку, де план обирають */
function formHtml(task, sessions, editing, owner, ownPlans, personal) {
    const off = owner ? "" : " disabled";
    const statuses = Object.entries(TASK_STATUS_LABELS);
    return `<form class="form" id="taskForm" novalidate>
        <label class="field-label" for="tTitle">Назва</label>
        <input class="field-input" id="tTitle" type="text" maxlength="200" autocomplete="off" value="${escapeHtml(task.title || "")}"${off}>

        <label class="field-label" for="tStatus">Статус</label>
        <select class="field-input" id="tStatus"${off}>${optionsHtml(statuses, task.status)}</select>

        <div class="form" id="minutesField"${task.status === "done" ? "" : " hidden"}>
            <label class="field-label" for="tMinutes">Витрачений час, хв (необов'язково)</label>
            <input class="field-input" id="tMinutes" type="number" inputmode="numeric" min="1" max="1440" step="1" value="${escapeHtml(task.actual_minutes || "")}"${off}>
            <p class="field-hint">Якщо завдання пов'язане із заняттям, цей час не додається до загальних годин.</p>
        </div>

        ${ownPlans ? planField(ownPlans) : ""}

        <div class="form" id="sessionField"${personal ? " hidden" : ""}>
            <label class="field-label" for="tSession">Заняття</label>
            <select class="field-input" id="tSession"${off}>${sessionOptions(sessions, task.study_session_id)}</select>
        </div>

        <label class="field-label" for="tDue">Термін</label>
        <input class="field-input" id="tDue" type="date" value="${escapeHtml(task.due_date || "")}"${off}>

        <label class="field-label" for="tDesc">Опис</label>
        <textarea class="field-input" id="tDesc" maxlength="2000" rows="4"${off}>${escapeHtml(task.description || "")}</textarea>

        <p class="field-error" id="formError" role="alert" hidden></p>
        ${owner ? `<div class="profile-actions">
            <button class="main-button" id="saveBtn" type="submit">Зберегти</button>
            <button class="secondary-button" id="cancelBtn" type="button">Скасувати</button>
            ${editing ? '<button class="danger-button" id="deleteBtn" type="button">Видалити завдання</button>' : ""}
        </div>` : '<p class="readonly-note">Ви можете лише переглядати це завдання.</p>'}
    </form>`;
}

export async function showTaskForm(params) {
    const screen = beginScreen();
    const editing = !!params.taskId;
    /* #/task/new: план обирається у формі */
    const choosing = !editing && !params.planId;
    setTitle(editing ? "Завдання" : "Нове завдання");
    showLoading();

    let task = { status: "not_started" };
    let history = [];
    let plan = null;          // null: особисте завдання
    let sessions = [];
    let ownPlans = null;
    try {
        if (editing) {
            [task, history] = await Promise.all([
                progress.getTask(params.taskId),
                progress.getTaskHistory(params.taskId)
            ]);
        }
        const planId = editing ? task.plan_id : params.planId;
        if (planId) {
            [plan, sessions] = await Promise.all([
                planning.getPlan(planId),
                planning.listSessions(planId)
            ]);
        } else if (choosing) {
            ownPlans = (await planning.listPlans()).filter(function (p) { return p.role === "owner"; });
        }
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showTaskForm(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    const owner = !plan || plan.role === "owner";
    if (!owner && !editing) {
        render(emptyHtml(ICONS.alert, "Недостатньо прав", "Додавати завдання може лише власник плану."));
        return;
    }
    const listHash = plan ? "#/plan/" + plan.plan_id + "/tasks" : "#/tasks";

    render(formHtml(task, sessions, editing, owner, ownPlans, !plan) + historyHtml(history));
    if (!owner) return;

    const form = document.getElementById("taskForm");
    const titleInput = document.getElementById("tTitle");
    const formError = document.getElementById("formError");
    const deleteBtn = document.getElementById("deleteBtn");
    const cancelBtn = document.getElementById("cancelBtn");
    const buttons = [document.getElementById("saveBtn"), cancelBtn, deleteBtn];

    function showFormError(text) {
        formError.textContent = text;
        formError.hidden = false;
        haptic("error");
    }

    /* Зміна плану: підвантажуємо його заняття. Номер запиту відсікає застарілі відповіді. */
    const planSelect = document.getElementById("tPlan");
    let sessionsRequest = 0;
    if (planSelect) {
        planSelect.addEventListener("change", async function () {
            const mine = ++sessionsRequest;
            const field = document.getElementById("sessionField");
            const select = document.getElementById("tSession");
            select.innerHTML = sessionOptions([], null);
            field.hidden = !planSelect.value;
            if (!planSelect.value) return;
            try {
                const list = await planning.listSessions(Number(planSelect.value));
                if (mine === sessionsRequest && isCurrent(screen)) select.innerHTML = sessionOptions(list, null);
            } catch (error) {
                if (mine === sessionsRequest && isCurrent(screen)) showFormError(friendlyError(error));
            }
        });
    }

    const statusSelect = document.getElementById("tStatus");
    const minutesInput = document.getElementById("tMinutes");
    statusSelect.addEventListener("change", function () {
        document.getElementById("minutesField").hidden = statusSelect.value !== "done";
    });

    if (!editing) titleInput.focus();
    cancelBtn.addEventListener("click", function () { back(listHash); });

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        formError.hidden = true;
        const title = titleInput.value.trim();
        if (!title) {
            showFormError("Введіть назву завдання.");
            titleInput.focus();
            return;
        }
        const session = document.getElementById("tSession").value;
        const payload = {
            title: title,
            status: statusSelect.value,
            study_session_id: session ? Number(session) : null,
            due_date: document.getElementById("tDue").value || null,
            description: document.getElementById("tDesc").value.trim() || null
        };
        /* Приховане поле не надсилаємо, щоб не стерти збережений час */
        if (statusSelect.value === "done") {
            /* badInput: у числовому полі набрано не число */
            const empty = !minutesInput.value && !minutesInput.validity.badInput;
            payload.actual_minutes = empty ? null : parseMinutes(minutesInput.value);
            if (!empty && !payload.actual_minutes) {
                showFormError(MINUTES_ERROR);
                minutesInput.focus();
                return;
            }
        }
        setBusy(buttons, true);
        try {
            if (editing) await progress.updateTask(params.taskId, payload);
            else {
                const planId = planSelect ? Number(planSelect.value) : params.planId;
                if (planId) await progress.createTask(planId, payload);
                else await progress.createPersonalTask(payload);
            }
            haptic("success");
            showToast(editing ? "Зміни збережено" : "Завдання додано");
            if (isCurrent(screen)) back(listHash);
        } catch (error) {
            if (!isCurrent(screen)) return;
            showFormError(friendlyError(error));
            setBusy(buttons, false);
        }
    });

    if (deleteBtn) {
        deleteBtn.addEventListener("click", async function () {
            const ok = await confirmDialog("Видалити завдання «" + task.title + "»?");
            if (!ok) return;
            setBusy(buttons, true);
            try {
                await progress.deleteTask(params.taskId);
                haptic("success");
                showToast("Завдання видалено");
                if (isCurrent(screen)) back(listHash);
            } catch (error) {
                if (!isCurrent(screen)) return;
                showFormError(friendlyError(error));
                setBusy(buttons, false);
            }
        });
    }
}
