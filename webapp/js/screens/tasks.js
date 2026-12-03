/* Завдання плану: список і форма. Учасники без прав власника лише переглядають. */

import { planning, progress } from "../api.js";
import {
    TASK_STATUS_LABELS, escapeHtml, formatDateTime, formatEventDate
} from "../format.js";
import {
    ICONS, back, beginScreen, confirmDialog, emptyHtml, friendlyError, go, haptic,
    isCurrent, render, setBusy, setFab, setTitle, showError, showLoading, showToast
} from "../ui.js";

/* ---------- Список ---------- */

function taskItem(task) {
    return `<a class="item${task.status === "done" ? " item-done" : ""}" href="#/task/${task.task_id}">
        <div class="item-body">
            <span class="item-title">${escapeHtml(task.title)}</span>
            <span class="chip">${escapeHtml(TASK_STATUS_LABELS[task.status] || task.status)}</span>
            ${task.due_date ? `<span class="item-meta">Термін: ${escapeHtml(formatEventDate(task.due_date))}</span>` : ""}
        </div>
    </a>`;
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

    if (tasks.length === 0) {
        render(emptyHtml(ICONS.plans, "Завдань немає",
            owner ? "Додайте перше навчальне завдання." : "Власник плану ще нічого не додав.",
            owner ? "Додати завдання" : ""));
        if (owner) document.getElementById("emptyAction").addEventListener("click", add);
    } else {
        render('<div class="day-items">' + tasks.map(taskItem).join("") + "</div>");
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

function formHtml(task, sessions, editing, owner) {
    const off = owner ? "" : " disabled";
    const statuses = Object.entries(TASK_STATUS_LABELS);
    return `<form class="form" id="taskForm" novalidate>
        <label class="field-label" for="tTitle">Назва</label>
        <input class="field-input" id="tTitle" type="text" maxlength="200" autocomplete="off" value="${escapeHtml(task.title || "")}"${off}>

        <label class="field-label" for="tStatus">Статус</label>
        <select class="field-input" id="tStatus"${off}>${optionsHtml(statuses, task.status)}</select>

        <label class="field-label" for="tSession">Заняття</label>
        <select class="field-input" id="tSession"${off}>${sessionOptions(sessions, task.study_session_id)}</select>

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
    setTitle(editing ? "Завдання" : "Нове завдання");
    showLoading();

    let task = { status: "not_started" };
    let history = [];
    let plan;
    let sessions;
    try {
        if (editing) {
            [task, history] = await Promise.all([
                progress.getTask(params.taskId),
                progress.getTaskHistory(params.taskId)
            ]);
        }
        const planId = editing ? task.plan_id : params.planId;
        [plan, sessions] = await Promise.all([
            planning.getPlan(planId),
            planning.listSessions(planId)
        ]);
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showTaskForm(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    const owner = plan.role === "owner";
    if (!owner && !editing) {
        render(emptyHtml(ICONS.alert, "Недостатньо прав", "Додавати завдання може лише власник плану."));
        return;
    }
    const listHash = "#/plan/" + plan.plan_id + "/tasks";

    render(formHtml(task, sessions, editing, owner) + historyHtml(history));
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
            status: document.getElementById("tStatus").value,
            study_session_id: session ? Number(session) : null,
            due_date: document.getElementById("tDue").value || null,
            description: document.getElementById("tDesc").value.trim() || null
        };
        setBusy(buttons, true);
        try {
            if (editing) await progress.updateTask(params.taskId, payload);
            else await progress.createTask(plan.plan_id, payload);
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
