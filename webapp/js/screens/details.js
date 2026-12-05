/* Перегляд заняття або події для учасників плану: #/session/12, #/event/3.
   Змінювати не можна; коментарі залежно від ролі. Власника ведемо на форму редагування. */

import { planning } from "../api.js";
import { mountComments } from "../comments.js";
import { mountCompletion } from "../completion.js";
import {
    ACTIVITY_LABELS, EVENT_LABELS, dateKey, escapeHtml, formatDayHeading,
    formatDuration, formatTimeRange
} from "../format.js";
import {
    beginScreen, friendlyError, isCurrent, render, setTitle, showError, showLoading
} from "../ui.js";

function detailsHtml(kind, item) {
    const isSession = kind === "session";
    const type = isSession
        ? ACTIVITY_LABELS[item.activity_type] || item.activity_type
        : EVENT_LABELS[item.event_type] || item.event_type;
    const when = isSession
        ? formatDayHeading(dateKey(new Date(item.start_time))) + ", " +
          formatTimeRange(item.start_time, item.duration_minutes) +
          " (" + formatDuration(item.duration_minutes) + ")"
        : formatDayHeading(item.event_date);

    return `<div class="details-card">
        <h2 class="item-title">${escapeHtml(item.title)}</h2>
        <span class="chip">${escapeHtml(type)}</span>
        <span class="item-meta">${escapeHtml(when)}</span>
        ${item.description ? `<p class="comment-body">${escapeHtml(item.description)}</p>` : ""}
    </div>`;
}

async function showDetails(kind, id, retry) {
    const screen = beginScreen();
    setTitle(kind === "session" ? "Заняття" : "Подія");
    showLoading();

    let item, plan;
    try {
        item = kind === "session" ? await planning.getSession(id) : await planning.getEvent(id);
        plan = await planning.getPlan(item.plan_id);
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), retry);
        return;
    }
    if (!isCurrent(screen)) return;

    if (plan.role === "owner") {
        location.replace("#/" + kind + "/" + id + "/edit");
        return;
    }

    render(`
        ${detailsHtml(kind, item)}
        <div id="completionBox"></div>
        <h3 class="section-title">Коментарі</h3>
        <div id="commentsBox"></div>
    `);
    mountCompletion(kind, id, screen);
    mountComments(kind, id, screen, plan.role);
}

export function showSessionView(params) {
    return showDetails("session", params.sessionId, function () { showSessionView(params); });
}

export function showEventView(params) {
    return showDetails("event", params.eventId, function () { showEventView(params); });
}
