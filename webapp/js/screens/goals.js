/* Цілі плану: порівняння поточних результатів із запланованими. */

import { planning, progress } from "../api.js";
import {
    GOAL_METRIC_LABELS, GOAL_STATE_LABELS, escapeHtml, formatEventDate, formatGoalValue
} from "../format.js";
import {
    ICONS, back, beginScreen, confirmDialog, emptyHtml, friendlyError, go, haptic,
    isCurrent, render, setBusy, setFab, setTitle, showError, showLoading, showToast
} from "../ui.js";
import { barHtml } from "../widgets.js";

/* ---------- Список ---------- */

function goalCard(goal, owner) {
    const tag = owner ? "a" : "div";
    const href = owner ? ` href="#/goal/${goal.goal_id}"` : "";
    const badge = goal.state === "overdue" ? " badge-alert" : goal.state === "achieved" ? " badge-owner" : "";
    return `<${tag} class="progress-card"${href}>
        <span class="progress-head"><span>${escapeHtml(goal.title)}</span><span>${goal.percent}%</span></span>
        ${barHtml(goal.percent)}
        <span class="item-meta">${escapeHtml(GOAL_METRIC_LABELS[goal.metric] || goal.metric)}:
            ${escapeHtml(formatGoalValue(goal.metric, goal.current_value))} з ${escapeHtml(formatGoalValue(goal.metric, goal.target_value))}</span>
        ${goal.deadline ? `<span class="item-meta">Термін: ${escapeHtml(formatEventDate(goal.deadline))}</span>` : ""}
        <span><span class="badge${badge}">${escapeHtml(GOAL_STATE_LABELS[goal.state] || goal.state)}</span></span>
    </${tag}>`;
}

export async function showGoals(params) {
    const screen = beginScreen();
    setTitle("Цілі");
    showLoading();

    let plan;
    let goals;
    try {
        [plan, goals] = await Promise.all([
            planning.getPlan(params.planId),
            progress.listGoals(params.planId)
        ]);
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showGoals(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    const owner = plan.role === "owner";
    const add = function () { go("#/plan/" + params.planId + "/goal/new"); };

    if (goals.length === 0) {
        render(emptyHtml(ICONS.plans, "Цілей немає",
            owner ? "Задайте, чого хочете досягти в цьому плані." : "Власник плану ще не задав цілей.",
            owner ? "Додати ціль" : ""));
        if (owner) document.getElementById("emptyAction").addEventListener("click", add);
    } else {
        render('<div class="progress-list">' +
            goals.map(function (goal) { return goalCard(goal, owner); }).join("") + "</div>");
    }
    if (owner) setFab(add, "Додати ціль");
}

/* ---------- Форма ---------- */

function formHtml(goal, editing) {
    const options = Object.entries(GOAL_METRIC_LABELS).map(function (entry) {
        return `<option value="${entry[0]}"${entry[0] === goal.metric ? " selected" : ""}>${escapeHtml(entry[1])}</option>`;
    }).join("");
    return `<form class="form" id="goalForm" novalidate>
        <label class="field-label" for="gTitle">Назва</label>
        <input class="field-input" id="gTitle" type="text" maxlength="200" autocomplete="off" value="${escapeHtml(goal.title || "")}">

        <label class="field-label" for="gMetric">Критерій</label>
        <select class="field-input" id="gMetric">${options}</select>

        <label class="field-label" for="gTarget">Цільове значення</label>
        <input class="field-input" id="gTarget" type="number" inputmode="decimal" min="0.01" step="any" value="${escapeHtml(String(goal.target_value || ""))}">

        <label class="field-label" for="gDeadline">Термін</label>
        <input class="field-input" id="gDeadline" type="date" value="${escapeHtml(goal.deadline || "")}">
        <p class="field-hint">Термін необов'язковий.</p>

        <p class="field-error" id="formError" role="alert" hidden></p>
        <div class="profile-actions">
            <button class="main-button" id="saveBtn" type="submit">Зберегти</button>
            <button class="secondary-button" id="cancelBtn" type="button">Скасувати</button>
            ${editing ? '<button class="danger-button" id="deleteBtn" type="button">Видалити ціль</button>' : ""}
        </div>
    </form>`;
}

export async function showGoalForm(params) {
    const screen = beginScreen();
    const editing = !!params.goalId;
    setTitle(editing ? "Редагування цілі" : "Нова ціль");
    showLoading();

    let goal = { metric: "study_hours" };
    let plan;
    try {
        if (editing) goal = await progress.getGoal(params.goalId);
        plan = await planning.getPlan(editing ? goal.plan_id : params.planId);
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showGoalForm(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    if (plan.role !== "owner") {
        render(emptyHtml(ICONS.alert, "Недостатньо прав", "Змінювати цілі може лише власник плану."));
        return;
    }
    const listHash = "#/plan/" + plan.plan_id + "/goals";

    render(formHtml(goal, editing));

    const form = document.getElementById("goalForm");
    const titleInput = document.getElementById("gTitle");
    const targetInput = document.getElementById("gTarget");
    const formError = document.getElementById("formError");
    const cancelBtn = document.getElementById("cancelBtn");
    const deleteBtn = document.getElementById("deleteBtn");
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
            showFormError("Введіть назву цілі.");
            titleInput.focus();
            return;
        }
        const metric = document.getElementById("gMetric").value;
        const target = Number(targetInput.value);
        const max = metric === "completion_percent" ? 100 : 1000000;
        if (!(target >= 0.01 && target <= max)) {
            showFormError("Цільове значення має бути від 0,01 до " + max + ".");
            targetInput.focus();
            return;
        }
        const payload = {
            title: title,
            metric: metric,
            target_value: target,
            deadline: document.getElementById("gDeadline").value || null
        };
        setBusy(buttons, true);
        try {
            if (editing) await progress.updateGoal(params.goalId, payload);
            else await progress.createGoal(plan.plan_id, payload);
            haptic("success");
            showToast(editing ? "Зміни збережено" : "Ціль додано");
            if (isCurrent(screen)) back(listHash);
        } catch (error) {
            if (!isCurrent(screen)) return;
            showFormError(friendlyError(error));
            setBusy(buttons, false);
        }
    });

    if (deleteBtn) {
        deleteBtn.addEventListener("click", async function () {
            const ok = await confirmDialog("Видалити ціль «" + goal.title + "»?");
            if (!ok) return;
            setBusy(buttons, true);
            try {
                await progress.deleteGoal(params.goalId);
                haptic("success");
                showToast("Ціль видалено");
                if (isCurrent(screen)) back(listHash);
            } catch (error) {
                if (!isCurrent(screen)) return;
                showFormError(friendlyError(error));
                setBusy(buttons, false);
            }
        });
    }
}
