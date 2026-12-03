/* Статистика за посиланням: #/shared/<токен>. Лише перегляд. */

import { analytics } from "../api.js";
import { bindWeekChart } from "../charts.js";
import { escapeHtml } from "../format.js";
import { dynamicsHtml, goalsHtml, overviewHtml, periodLabel, timeHtml } from "../report.js";
import {
    ICONS, beginScreen, emptyHtml, friendlyError, go, isCurrent, render, setTitle,
    showError, showLoading
} from "../ui.js";

function blocked(title, text) {
    render(emptyHtml(ICONS.alert, title, text, "До моїх планів"));
    document.getElementById("emptyAction").addEventListener("click", function () { go("#/"); });
}

function formatUntil(iso) {
    return new Date(iso).toLocaleDateString("uk-UA", { day: "numeric", month: "long", year: "numeric" });
}

export async function showShared(params) {
    const screen = beginScreen();
    setTitle("Статистика");
    showLoading();

    let data;
    try {
        data = await analytics.shared(params.token);
    } catch (error) {
        if (!isCurrent(screen)) return;
        if (error.status === 404) {
            blocked("Посилання не знайдено", "Посилання недійсне або план уже видалено.");
        } else if (error.status === 410) {
            blocked("Посилання більше не діє", "Його відкликали або минув термін дії. Попросіть нове.");
        } else {
            showError(friendlyError(error), function () { showShared(params); });
        }
        return;
    }
    if (!isCurrent(screen)) return;

    const scope = data.plan_title !== null
        ? "План «" + data.plan_title + "»"
        : "Усі плани" + (data.include_personal ? " та особисті завдання" : "");

    const view = render(`
        <div class="shared-head">
            <p class="invite-plan">${escapeHtml(data.owner_name || "Користувач")}</p>
            <p class="field-hint">${escapeHtml(scope)}</p>
            <p class="period-label">${escapeHtml(periodLabel(data.period))}</p>
            <p class="field-hint">Посилання діє до ${escapeHtml(formatUntil(data.expires_at))}</p>
        </div>
        ${overviewHtml(data)}
        ${timeHtml(data.time, data.plan_title === null)}
        ${dynamicsHtml(data.weeks, data.streaks)}
        ${goalsHtml(data.goals.map(function (goal) {
            return Object.assign({ title: "" }, goal);
        }), false)}
    `);
    bindWeekChart(view, data.weeks);
}
