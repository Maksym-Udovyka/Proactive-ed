/* Екран плану: опис, вкладки «Хронологія / Заняття / Події». */

import { planning, progress } from "../api.js";
import {
    ACTIVITY_LABELS, EVENT_LABELS, ROLE_LABELS, dateKey, escapeHtml,
    formatDayHeading, formatDuration, formatTimeRange, groupTimeline
} from "../format.js";
import {
    ICONS, beginScreen, emptyHtml, friendlyError, go, haptic, isCurrent, keepScroll,
    render, setFab, setHeaderAction, setTitle, showError, showLoading, showToast
} from "../ui.js";
import { bindChecks, checkRow } from "../checks.js";
import { barHtml } from "../widgets.js";

const tg = window.Telegram && window.Telegram.WebApp;

/* Остання відкрита вкладка запам'ятовується, щоб після редагування
   повертатися туди ж, а не на «Хронологію» */
let lastPlanId = null;
let lastTab = "timeline";

/* ---------- Елементи списку ---------- */

const DONE_MARK = '<span class="done-mark">✓ Виконано</span>';

function sessionItem(session, owner, done) {
    const times = formatTimeRange(session.start_time, session.duration_minutes).split("–");
    const tag = owner ? "a" : "div";
    const href = owner ? ' href="#/session/' + session.study_session_id + '/edit"' : "";
    return `<${tag} class="item item-session${done ? " item-done" : ""}"${href}>
        <div class="item-time">${escapeHtml(times[0])}<br>${escapeHtml(times[1])}</div>
        <div class="item-body">
            <span class="item-title">${escapeHtml(session.title)}</span>
            <span class="chip">${escapeHtml(ACTIVITY_LABELS[session.activity_type] || session.activity_type)}</span>
            <span class="item-meta">${escapeHtml(formatDuration(session.duration_minutes))}</span>
            ${done ? DONE_MARK : ""}
        </div>
    </${tag}>`;
}

function eventItem(event, owner, done) {
    const tag = owner ? "a" : "div";
    const href = owner ? ' href="#/event/' + event.event_id + '/edit"' : "";
    return `<${tag} class="item item-event${done ? " item-done" : ""}"${href}>
        <div class="item-time">Подія</div>
        <div class="item-body">
            <span class="item-title">${escapeHtml(event.title)}</span>
            <span class="chip">${escapeHtml(EVENT_LABELS[event.event_type] || event.event_type)}</span>
            ${event.description ? `<span class="item-meta">${escapeHtml(event.description)}</span>` : ""}
            ${done ? DONE_MARK : ""}
        </div>
    </${tag}>`;
}

/* Чи настав час елемента. Лише для вигляду кружка: остаточно вирішує сервер. */
function isEarly(item) {
    if (item.kind === "session") return new Date(item.start_time) > new Date();
    return (item.event_type === "exam" || item.event_type === "test") &&
        item.event_date > dateKey(new Date());
}

/* Якщо прогрес недоступний (stats немає), рядки показуються без кружків */
function itemRow(item, owner, stats) {
    const isEvent = item.kind === "event";
    const id = isEvent ? item.event_id : item.study_session_id;
    const ids = stats ? (isEvent ? stats.completed_event_ids : stats.completed_session_ids) : [];
    const done = ids.includes(id);
    const html = isEvent ? eventItem(item, owner, done) : sessionItem(item, owner, done);
    if (!stats) return html;
    return checkRow(html, {
        kind: item.kind, id: id, title: item.title, done: done,
        disabled: !owner, dimmed: !done && isEarly(item)
    });
}

function dayHtml(group, owner, stats) {
    const items = group.items.map(function (item) { return itemRow(item, owner, stats); }).join("");
    return `<section class="day">
        <h3 class="day-title">${escapeHtml(formatDayHeading(group.key))}</h3>
        <div class="day-items">${items}</div>
    </section>`;
}

/* ---------- Відмітка в один дотик ---------- */

async function toggleDone(state, kind, id, wasDone) {
    let failed = false;
    try {
        if (wasDone) await progress.unmark(kind, id);
        else await progress.mark(kind, id);
        haptic("success");
    } catch (error) {
        failed = true;
        haptic("error");
        if (isCurrent(state.screen)) showToast(friendlyError(error));
    }
    try {
        state.stats = await progress.plan(state.plan.plan_id);
    } catch (error) {
        if (!failed && isCurrent(state.screen)) showToast("Збережено. Оновіть екран.");
        return;
    }
    if (isCurrent(state.screen)) keepScroll(function () { draw(state); });
}

/* ---------- Додавання ---------- */

function addSession(planId) { go("#/plan/" + planId + "/session/new"); }
function addEvent(planId) { go("#/plan/" + planId + "/event/new"); }

/* На вкладці «Хронологія» просимо обрати, що додати */
function chooseNew(planId) {
    if (tg && tg.showPopup && tg.isVersionAtLeast && tg.isVersionAtLeast("6.2")) {
        tg.showPopup({
            title: "Що додати?",
            message: "Оберіть, що створити в цьому плані.",
            buttons: [
                { id: "session", type: "default", text: "Заняття" },
                { id: "event", type: "default", text: "Подія" },
                { type: "cancel" }
            ]
        }, function (id) {
            if (id === "session") addSession(planId);
            else if (id === "event") addEvent(planId);
        });
    } else {
        addSession(planId);
    }
}

function addAction(tab, planId) {
    if (tab === "sessions") return function () { addSession(planId); };
    if (tab === "events") return function () { addEvent(planId); };
    return function () { chooseNew(planId); };
}

/* Картка-вхід на екран прогресу. Якщо сервіс прогресу недоступний,
   план усе одно показується, а картка лишається звичайним посиланням. */
function progressLink(planId, stats) {
    const value = stats ? stats.overall.percent : null;
    return `<a class="progress-card" href="#/plan/${planId}/progress">
        <span class="progress-head"><span>Прогрес</span><span>${stats ? value + "%" : "›"}</span></span>
        ${stats ? barHtml(value) : ""}
    </a>`;
}

/* ---------- Малювання екрана ---------- */

const EMPTY = {
    timeline: { title: "У плані поки порожньо", text: "Додайте перше заняття або подію.", button: "Додати" },
    sessions: { title: "Занять немає", text: "Додайте навчальне заняття: лекцію, практичну, читання чи самостійне навчання.", button: "Додати заняття" },
    events: { title: "Подій немає", text: "Додайте іспит, контрольну або дедлайн.", button: "Додати подію" }
};

function draw(state) {
    const plan = state.plan;
    const owner = plan.role === "owner";
    const sessions = state.items.filter(function (item) { return item.kind === "session"; });
    const events = state.items.filter(function (item) { return item.kind === "event"; });

    const shown = lastTab === "sessions" ? sessions
        : lastTab === "events" ? events
        : state.items;

    const tabs = [
        ["timeline", "Хронологія"],
        ["sessions", "Заняття (" + sessions.length + ")"],
        ["events", "Події (" + events.length + ")"]
    ].map(function (tab) {
        return `<button class="tab" type="button" role="tab" data-tab="${tab[0]}"
            aria-selected="${tab[0] === lastTab}">${tab[1]}</button>`;
    }).join("");

    let body;
    if (shown.length === 0) {
        const empty = EMPTY[lastTab];
        body = emptyHtml(
            lastTab === "events" ? ICONS.calendar : ICONS.plans,
            empty.title,
            owner ? empty.text : "Власник плану ще нічого не додав.",
            owner ? empty.button : ""
        );
    } else {
        body = groupTimeline(shown).map(function (group) { return dayHtml(group, owner, state.stats); }).join("");
    }

    /* НОВЕ: рядок-вхід на екран «Учасники» для всіх ролей */
    render(`
        ${plan.description ? `<p class="plan-description">${escapeHtml(plan.description)}</p>` : ""}
        <div class="plan-meta">
            <span class="badge${owner ? " badge-owner" : ""}">${escapeHtml(ROLE_LABELS[plan.role] || plan.role)}</span>
            <span class="plan-links">
                <a class="members-link" href="#/plan/${plan.plan_id}/comments">Коментарі</a>
                <a class="members-link" href="#/plan/${plan.plan_id}/members">Учасники</a>
            </span>
        </div>
        ${progressLink(plan.plan_id, state.stats)}
        <div class="tabs" role="tablist">${tabs}</div>
        ${body}
        ${owner ? "" : `<p class="readonly-note">${plan.role === "commenter"
            ? "Ви можете переглядати цей план і залишати коментарі."
            : "Ви можете лише переглядати цей план."}</p>`}
    `);

    document.querySelectorAll(".tab").forEach(function (button) {
        button.addEventListener("click", function () {
            lastTab = button.dataset.tab;
            draw(state);
        });
    });

    bindChecks(function (kind, id, wasDone) { return toggleDone(state, kind, id, wasDone); });

    if (owner) {
        const add = addAction(lastTab, plan.plan_id);
        const emptyButton = document.getElementById("emptyAction");
        if (emptyButton) emptyButton.addEventListener("click", add);
        setFab(add, lastTab === "events" ? "Додати подію" : lastTab === "sessions" ? "Додати заняття" : "Додати");
    }
}

export async function showPlan(params) {
    const screen = beginScreen();
    const planId = params.planId;

    if (lastPlanId !== planId) {
        lastPlanId = planId;
        lastTab = "timeline";
    }

    setTitle("План");
    showLoading();

    let plan;
    let items;
    let stats;
    try {
        const result = await Promise.all([
            planning.getPlan(planId),
            planning.timeline(planId),
            progress.plan(planId).catch(function () { return null; })
        ]);
        plan = result[0];
        items = result[1];
        stats = result[2];
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showPlan(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    setTitle(plan.title);
    if (plan.role === "owner") {
        setHeaderAction("Змінити", function () { go("#/plan/" + planId + "/edit"); });
    }
    draw({ screen: screen, plan: plan, items: items, stats: stats });
}