/* Власна аналітика: #/analytics та #/plan/5/analytics. */

import { analytics, planning } from "../api.js";
import { bindWeekChart } from "../charts.js";
import { dateKey, escapeHtml, formatDuration, formatEventDate, parseDateOnly, todayKey } from "../format.js";
import { activityLabel, dynamicsHtml, goalsHtml, overviewHtml, perWeek, periodLabel, timeHtml } from "../report.js";
import {
    ICONS, beginScreen, emptyHtml, friendlyError, go, isCurrent, render, setHeaderAction,
    setTitle, showError, showLoading
} from "../ui.js";

const PERIODS = [["day", "День"], ["week", "Тиждень"], ["month", "Місяць"], ["all", "Увесь час"], ["custom", "Період"]];
const MAX_CUSTOM_DAYS = 366;

/* Вибір зберігається, поки застосунок відкритий: «Назад» повертає той самий звіт */
const filter = { period: "week", date: null, from: "", to: "", planId: null };
let requestId = 0;

function reportQuery(planId) {
    const query = { period: filter.period };
    if (planId) query.plan_id = planId;
    if (filter.period === "custom") {
        query.from = filter.from;
        query.to = filter.to;
    } else if (filter.period !== "all" && filter.date) {
        query.date = filter.date;
    }
    return query;
}

/* Сусідній день, тиждень або місяць; from - початок показаного періоду */
function shiftDate(from, direction) {
    const date = parseDateOnly(from);
    if (filter.period === "month") return dateKey(new Date(date.getFullYear(), date.getMonth() + direction, 1));
    const days = filter.period === "week" ? 7 : 1;
    return dateKey(new Date(date.getFullYear(), date.getMonth(), date.getDate() + direction * days));
}

function customError(from, to) {
    if (!from || !to) return "Вкажіть обидві дати.";
    if (from > to) return "Початок не може бути пізніше за кінець.";
    const days = Math.round((parseDateOnly(to) - parseDateOnly(from)) / 86400000) + 1;
    if (days > MAX_CUSTOM_DAYS) return "Період не може бути довшим за " + MAX_CUSTOM_DAYS + " днів.";
    return "";
}

function recommendationText(item) {
    const hours = formatDuration;
    switch (item.code) {
    case "overdue_tasks":
        return ["Прострочених завдань: " + item.count + ". Почніть із найдавніших.", "#/tasks"];
    case "overdue_deadlines":
        return ["Прострочених дедлайнів: " + item.count + ". Перевірте події планів.", ""];
    case "goal_at_risk":
        return ["Ціль «" + item.title + "» під загрозою" +
            (item.required_per_week != null ? ": потрібно " + perWeek(item.metric, item.required_per_week) + " на тиждень" : "") +
            (item.recent_per_week != null ? ", зараз " + perWeek(item.metric, item.recent_per_week) : "") + ".",
            "#/goal/" + item.goal_id];
    case "goal_overdue":
        return ["Термін цілі «" + item.title + "» минув. Перенесіть дедлайн або перегляньте значення.", "#/goal/" + item.goal_id];
    case "lagging_plan":
        return ["План «" + item.title + "»: виконано " + item.done + " з " + item.total + ". Приділіть йому більше часу.",
            "#/plan/" + item.plan_id + "/progress"];
    case "lagging_activity":
        return ["«" + activityLabel(item.activity_type) + "»: виконано " + item.done + " з " + item.total +
            ". Заплануйте ці заняття на зручніший час.", ""];
    case "time_shortfall":
        return ["На заняття пішло " + hours(item.actual_minutes) + " із запланованих " + hours(item.planned_minutes) +
            ". Плануйте реалістичніше.", ""];
    case "many_postponed":
        return ["Відкладених завдань: " + item.count + ". Поверніть їх у роботу або видаліть зайві.", "#/tasks"];
    case "no_activity":
        return ["Немає активності " + item.days + " днів. Почніть із невеликого заняття.", ""];
    default:
        return null;
    }
}

function adviceHtml(insights) {
    const items = insights.recommendations.map(recommendationText).filter(Boolean).map(function (pair) {
        const text = escapeHtml(pair[0]);
        return pair[1]
            ? `<a class="nav-row advice" href="${pair[1]}"><span>${text}</span><span>›</span></a>`
            : `<div class="nav-row advice"><span>${text}</span></div>`;
    }).join("");
    let html = `<h3 class="section-title">Рекомендації</h3>` + (items
        ? `<div class="progress-list">${items}</div>`
        : '<p class="field-hint">Проблемних напрямів не знайдено.</p>');

    const problems = insights.problems;
    if (problems.overdue_tasks.length) {
        const tasks = problems.overdue_tasks.map(function (task) {
            return `<a class="item" href="#/task/${task.task_id}"><span class="item-body">
                <span class="item-title">${escapeHtml(task.title)}</span>
                <span class="item-meta">термін: ${escapeHtml(formatEventDate(task.due_date))}</span>
            </span></a>`;
        }).join("");
        const more = problems.overdue_tasks_total - problems.overdue_tasks.length;
        html += `<h3 class="section-title">Прострочені завдання (${problems.overdue_tasks_total})</h3>
            <div class="day-items">${tasks}</div>
            ${more > 0 ? `<p class="field-hint">Ще ${more}.</p>` : ""}`;
    }
    return html;
}

function filtersHtml(plans, planId, fixedPlan) {
    const chips = PERIODS.map(function (pair) {
        return `<button class="chip-button period-chip" type="button" data-period="${pair[0]}"
            aria-pressed="${pair[0] === filter.period}">${pair[1]}</button>`;
    }).join("");
    const options = plans.map(function (plan) {
        return `<option value="${plan.plan_id}"${plan.plan_id === planId ? " selected" : ""}>${escapeHtml(plan.title)}</option>`;
    }).join("");
    const select = fixedPlan
        ? `<p class="plan-description">${escapeHtml(fixedPlan.title)}</p>`
        : `<select class="field-input" id="planFilter" aria-label="План"><option value="">Усі плани й особисті завдання</option>${options}</select>`;

    return `<div class="filters">
        ${select}
        <div class="quick-values">${chips}</div>
        <div class="period-nav" id="periodNav" hidden>
            <button class="icon-button" id="prevPeriod" type="button" aria-label="Попередній період">‹</button>
            <span class="period-label" id="periodLabel" aria-live="polite"></span>
            <button class="icon-button" id="nextPeriod" type="button" aria-label="Наступний період">›</button>
        </div>
        <form class="form" id="customForm" novalidate hidden>
            <div class="date-pair">
                <label class="field-label" for="fromInput">З
                    <input class="field-input" id="fromInput" type="date"></label>
                <label class="field-label" for="toInput">По
                    <input class="field-input" id="toInput" type="date"></label>
            </div>
            <p class="field-error" id="periodError" role="alert" hidden></p>
            <button class="secondary-button" type="submit">Показати</button>
        </form>
    </div>
    <div id="report"></div>`;
}

export async function showAnalytics(params) {
    const screen = beginScreen();
    setTitle("Аналітика");
    showLoading();

    let plans;
    try {
        plans = (await planning.listPlans()).filter(function (plan) { return plan.role === "owner"; });
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showAnalytics(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    const byId = function (id) { return plans.find(function (plan) { return plan.plan_id === id; }); };
    const fixedPlan = params.planId ? byId(params.planId) : null;
    if (params.planId && !fixedPlan) {
        render(emptyHtml(ICONS.alert, "Аналітика недоступна", "Статистика рахується лише за вашими власними планами."));
        return;
    }
    if (filter.planId && !byId(filter.planId)) filter.planId = null;
    const planId = function () { return fixedPlan ? fixedPlan.plan_id : filter.planId; };

    setHeaderAction("Поділитися", function () { go("#/analytics/shares"); });
    const view = render(filtersHtml(plans, planId(), fixedPlan));
    const find = function (id) { return view.querySelector("#" + id); };
    const report = find("report");
    let shown = null; // період з останньої відповіді сервера

    function syncControls() {
        view.querySelectorAll(".period-chip").forEach(function (chip) {
            chip.setAttribute("aria-pressed", String(chip.dataset.period === filter.period));
        });
        find("customForm").hidden = filter.period !== "custom";
        find("periodNav").hidden = filter.period === "all" || filter.period === "custom";
        find("fromInput").value = filter.from;
        find("toInput").value = filter.to;
    }

    async function load() {
        const mine = ++requestId;
        const stale = function () { return mine !== requestId || !isCurrent(screen); };
        shown = null;
        syncControls();
        find("periodLabel").textContent = "…";
        report.innerHTML = '<div class="view-center"><div class="spinner" aria-hidden="true"></div></div>';

        const query = reportQuery(planId());
        let results;
        try {
            results = await Promise.all([
                analytics.statistics(query),
                analytics.dynamics(planId() ? { plan_id: planId() } : {}),
                analytics.insights(query)
            ]);
        } catch (error) {
            if (stale()) return;
            report.innerHTML = `<div class="empty" role="alert">
                <p class="empty-text">${escapeHtml(friendlyError(error))}</p>
                <button class="main-button" id="reportRetry" type="button">Спробувати ще раз</button></div>`;
            find("reportRetry").addEventListener("click", load);
            return;
        }
        if (stale()) return;

        const [statistics, dynamics, insights] = results;
        shown = statistics.period;
        find("periodLabel").textContent = periodLabel(shown);
        report.innerHTML =
            (filter.period === "custom" ? `<p class="period-label">${escapeHtml(periodLabel(shown))}</p>` : "") +
            overviewHtml(statistics) +
            adviceHtml(insights) +
            timeHtml(statistics.time, !planId()) +
            dynamicsHtml(dynamics.weeks, dynamics.streaks, dynamics.change) +
            goalsHtml(insights.goals, true);
        bindWeekChart(report, dynamics.weeks);
    }

    view.querySelectorAll(".period-chip").forEach(function (chip) {
        chip.addEventListener("click", function () {
            const next = chip.dataset.period;
            if (next === "custom" && !filter.from) {
                const today = todayKey();
                filter.from = (shown && shown.from) || today.slice(0, 8) + "01";
                filter.to = (shown && shown.to) || today;
            }
            filter.period = next;
            filter.date = null;
            find("periodError").hidden = true;
            load();
        });
    });

    [["prevPeriod", -1], ["nextPeriod", 1]].forEach(function (pair) {
        find(pair[0]).addEventListener("click", function () {
            if (!shown) return; // попередній запит ще триває
            filter.date = shiftDate(shown.from, pair[1]);
            load();
        });
    });

    find("customForm").addEventListener("submit", function (event) {
        event.preventDefault();
        const from = find("fromInput").value, to = find("toInput").value;
        const message = customError(from, to);
        find("periodError").textContent = message;
        find("periodError").hidden = !message;
        if (message) return;
        filter.from = from;
        filter.to = to;
        load();
    });

    const planSelect = find("planFilter");
    if (planSelect) {
        planSelect.addEventListener("change", function () {
            filter.planId = Number(planSelect.value) || null;
            load();
        });
    }

    await load();
}
