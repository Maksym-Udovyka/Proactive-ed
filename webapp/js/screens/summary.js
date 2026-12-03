/* Зведення прогресу за всіма планами користувача. */

import { progress } from "../api.js";
import { formatDuration } from "../format.js";
import {
    ICONS, beginScreen, emptyHtml, friendlyError, isCurrent, render, setTitle,
    showError, showLoading
} from "../ui.js";
import { progressCard } from "../widgets.js";

function note(item) {
    return "Виконано " + item.overall.done + " з " + item.overall.total +
        " · " + formatDuration(item.minutes.done) + " з " + formatDuration(item.minutes.planned);
}

export async function showSummary() {
    const screen = beginScreen();
    setTitle("Мій прогрес");
    showLoading();

    let summary;
    try {
        summary = await progress.summary();
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), showSummary);
        return;
    }
    if (!isCurrent(screen)) return;

    const personal = summary.personal_tasks;
    if (summary.plans.length === 0 && personal.total === 0) {
        render(emptyHtml(ICONS.plans, "Поки нічого немає", "Прогрес з'явиться, коли буде план або завдання."));
        return;
    }

    const cards = summary.plans.map(function (item) {
        return progressCard(item.title, item.overall.percent + "%", item.overall.percent,
            note(item), "#/plan/" + item.plan_id + "/progress");
    }).join("");

    const personalCard = progressCard("Особисті завдання", personal.percent + "%", personal.percent,
        personal.total
            ? "Виконано " + personal.done + " з " + personal.total +
                (personal.minutes ? " · " + formatDuration(personal.minutes) : "")
            : "Поки нічого немає", "#/tasks");

    render(`
        <div class="progress-list">
            ${summary.plans.length ? progressCard("Усі плани", summary.overall.percent + "%", summary.overall.percent, note(summary)) : ""}
            ${personalCard}
        </div>
        ${cards ? `<h3 class="section-title">За планами</h3><div class="progress-list">${cards}</div>` : ""}
    `);
}
