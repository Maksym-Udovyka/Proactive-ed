/* Екран прогресу плану: відсотки, години, переходи до завдань, цілей та історії. */

import { planning, progress } from "../api.js";
import { TASK_STATUS_LABELS, escapeHtml, formatDuration } from "../format.js";
import {
    beginScreen, friendlyError, isCurrent, render, setTitle, showError, showLoading
} from "../ui.js";
import { progressCard } from "../widgets.js";

function counterNote(counter) {
    return counter.total ? "Виконано " + counter.done + " з " + counter.total : "Поки нічого немає";
}

function counterCard(title, counter, href) {
    return progressCard(title, counter.percent + "%", counter.percent, counterNote(counter), href);
}

export async function showProgress(params) {
    const screen = beginScreen();
    setTitle("Прогрес");
    showLoading();

    let stats, plan;
    try {
        [stats, plan] = await Promise.all([progress.plan(params.planId), planning.getPlan(params.planId)]);
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showProgress(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    const minutes = stats.minutes;
    const hoursPercent = minutes.planned ? Math.round(minutes.done * 100 / minutes.planned) : 0;
    const statuses = Object.keys(TASK_STATUS_LABELS)
        .filter(function (key) { return stats.tasks.by_status[key]; })
        .map(function (key) { return TASK_STATUS_LABELS[key] + ": " + stats.tasks.by_status[key]; })
        .join(", ");
    const base = "#/plan/" + params.planId;

    render(`
        <p class="plan-description">${escapeHtml(stats.title)}</p>
        <div class="progress-list">
            ${counterCard("Загальний прогрес", stats.overall)}
            ${progressCard("Години", formatDuration(minutes.done), hoursPercent,
                "Заплановано " + formatDuration(minutes.planned))}
            ${counterCard("Заняття", stats.sessions)}
            ${counterCard("Події", stats.events)}
            ${progressCard("Завдання", stats.tasks.percent + "%", stats.tasks.percent,
                statuses || "Поки нічого немає", base + "/tasks")}
        </div>
        <h3 class="section-title">Докладніше</h3>
        <div class="progress-list">
            <a class="nav-row" href="${base}/tasks"><span>Завдання</span><span>›</span></a>
            <a class="nav-row" href="${base}/goals"><span>Цілі</span><span>›</span></a>
            <a class="nav-row" href="${base}/history"><span>Історія виконання</span><span>›</span></a>
            ${plan.role === "owner"
                ? `<a class="nav-row" href="${base}/analytics"><span>Аналітика плану</span><span>›</span></a>`
                : ""}
        </div>
    `);
}
