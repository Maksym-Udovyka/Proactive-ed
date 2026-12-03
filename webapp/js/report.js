/* Блоки звіту, спільні для власної аналітики та статистики за посиланням. */

import { compareBarsHtml, weeklyChartHtml, weeksTableHtml } from "./charts.js";
import {
    ACTIVITY_LABELS, GOAL_METRIC_LABELS, escapeHtml, formatDuration, formatEventDate,
    formatGoalValue, formatNumber, parseDateOnly
} from "./format.js";
import { progressCard } from "./widgets.js";

const PACE_STATE_LABELS = {
    achieved: "Досягнуто",
    overdue: "Прострочено",
    no_deadline: "Без терміну",
    on_track: "Встигаєте",
    at_risk: "Під загрозою"
};

export function activityLabel(type) {
    return ACTIVITY_LABELS[type] || type;
}

export function periodLabel(period) {
    if (period.type === "all") return "Увесь час";
    if (period.type === "day") return formatEventDate(period.from);
    if (period.type === "month") {
        const text = parseDateOnly(period.from)
            .toLocaleDateString("uk-UA", { month: "long", year: "numeric" });
        return text.charAt(0).toUpperCase() + text.slice(1);
    }
    const sameYear = period.from.slice(0, 4) === period.to.slice(0, 4);
    const start = sameYear
        ? parseDateOnly(period.from).toLocaleDateString("uk-UA", { day: "numeric", month: "long" })
        : formatEventDate(period.from);
    return start + " – " + formatEventDate(period.to);
}

function section(title, body) {
    return `<h3 class="section-title">${escapeHtml(title)}</h3>${body}`;
}

function card(body) {
    return `<div class="chart-card">${body}</div>`;
}

function tile(label, value, note) {
    return `<div class="tile">
        <span class="item-meta">${escapeHtml(label)}</span>
        <span class="tile-value">${escapeHtml(value)}</span>
        <span class="item-meta">${escapeHtml(note)}</span>
    </div>`;
}

/* Підсумкові плитки, виконання та дедлайни. data: { time, execution, deadlines } */
export function overviewHtml(data) {
    const time = data.time, execution = data.execution, deadlines = data.deadlines;
    const counters = [execution.sessions, execution.events, execution.tasks];
    const done = counters.reduce(function (sum, c) { return sum + c.done; }, 0);
    const total = counters.reduce(function (sum, c) { return sum + c.total; }, 0);
    const rate = deadlines.on_time_percent;

    const tiles = `<div class="tiles">
        ${tile("Витрачений час", formatDuration(time.actual_minutes),
            "із завдань: " + formatDuration(time.task_minutes))}
        ${tile("План занять", formatDuration(time.planned_minutes),
            "на заняттях: " + formatDuration(time.session_minutes))}
        ${tile("Виконання", total ? Math.round(done * 100 / total) + "%" : "—",
            total ? done + " з " + total : "нічого не заплановано")}
        ${tile("Дедлайни вчасно", rate === null ? "—" : formatNumber(rate) + "%",
            deadlines.total ? "усього: " + deadlines.total : "дедлайнів немає")}
    </div>`;

    const cards = [["Заняття", execution.sessions], ["Події", execution.events], ["Завдання", execution.tasks]]
        .map(function (pair) {
            const c = pair[1];
            return progressCard(pair[0], c.total ? formatNumber(c.percent) + "%" : "—", c.percent,
                c.total ? "Виконано " + c.done + " з " + c.total : "Поки нічого немає");
        }).join("");

    const deadlineNote = deadlines.total
        ? `<p class="field-hint deadline-note">Дедлайни: вчасно ${deadlines.on_time}, із запізненням ${deadlines.late},
            прострочено ${deadlines.overdue}, ще попереду ${deadlines.pending}.</p>`
        : "";

    return tiles + section("Виконання плану", `<div class="progress-list">${cards}</div>${deadlineNote}`);
}

/* Розподіл часу за планами й типами занять */
export function timeHtml(time, withPlans) {
    let html = "";
    if (withPlans) {
        const rows = time.by_plan.map(function (p) {
            return { label: p.title, planned: p.planned_minutes, actual: p.actual_minutes };
        });
        if (time.personal_task_minutes) {
            rows.push({ label: "Особисті завдання", planned: 0, actual: time.personal_task_minutes });
        }
        html += section("Час за планами", card(compareBarsHtml(rows)));
    }
    html += section("Час за типами занять", card(compareBarsHtml(time.by_activity_type.map(function (a) {
        return { label: activityLabel(a.activity_type), planned: a.planned_minutes, actual: a.actual_minutes };
    }))));
    return html;
}

function signed(value, text) {
    if (!value) return "без змін";
    return (value > 0 ? "+" : "−") + text(Math.abs(value));
}

/* change необов'язковий: за посиланням його не передають */
export function dynamicsHtml(weeks, streaks, change) {
    const changeNote = change
        ? `<p class="field-hint">Останній повний тиждень проти попереднього: час ${signed(change.actual_minutes, formatDuration)},
            заняття ${signed(change.sessions_done, String)}, завдання ${signed(change.tasks_done, String)}.</p>`
        : "";
    const streakNote = `<p class="field-hint">Днів поспіль з активністю: ${streaks.current}
        (найдовша серія: ${streaks.longest}).${streaks.active_today ? "" : " Сьогодні активності ще не було."}</p>`;
    return section("Динаміка за " + weeks.length + " тижнів",
        card(weeklyChartHtml(weeks) + weeksTableHtml(weeks)) + streakNote + changeNote);
}

export function perWeek(metric, value) {
    if (metric === "completion_percent") return formatNumber(value) + "%";
    return formatGoalValue(metric, value);
}

/* linked: чи вести з картки на ціль (лише власна аналітика) */
export function goalsHtml(goals, linked) {
    if (!goals.length) return "";
    const cards = goals.map(function (goal) {
        const parts = [
            goal.plan_title,
            PACE_STATE_LABELS[goal.state] || goal.state,
            goal.deadline ? "до " + formatEventDate(goal.deadline) : ""
        ];
        if (goal.required_per_week != null) {
            parts.push("потрібно " + perWeek(goal.metric, goal.required_per_week) + " на тиждень");
        }
        if (goal.recent_per_week != null && goal.state !== "achieved") {
            parts.push("зараз " + perWeek(goal.metric, goal.recent_per_week));
        }
        return progressCard(
            goal.title || GOAL_METRIC_LABELS[goal.metric] || goal.metric,
            formatGoalValue(goal.metric, goal.current_value) + " з " + formatGoalValue(goal.metric, goal.target_value),
            goal.percent, parts.filter(Boolean).join(" · "),
            linked ? "#/goal/" + goal.goal_id : ""
        );
    }).join("");
    return section("Цілі", `<div class="progress-list">${cards}</div>`);
}
