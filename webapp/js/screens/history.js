/* Історія виконання: відмітки та зміни статусів завдань. */

import { progress } from "../api.js";
import {
    ACTIVITY_LABELS, EVENT_LABELS, TASK_STATUS_LABELS, escapeHtml, formatDateTime
} from "../format.js";
import {
    ICONS, beginScreen, emptyHtml, friendlyError, isCurrent, render, setTitle,
    showError, showLoading
} from "../ui.js";

function entryHtml(entry) {
    return `<div class="item">
        <div class="item-body">
            <span class="item-title">${escapeHtml(entry.title)}</span>
            <span class="item-meta">${escapeHtml(entry.text)}</span>
            <span class="item-meta">${escapeHtml(formatDateTime(entry.at))}</span>
        </div>
    </div>`;
}

/* Одна відмітка дає один запис, а знята ще й другий */
function completionEntries(row) {
    const labels = row.item_type === "session" ? ACTIVITY_LABELS : EVENT_LABELS;
    const kind = labels[row.item_kind] || row.item_kind;
    const entries = [{ title: row.title, text: kind + ": позначено виконаним", at: row.completed_at }];
    if (row.revoked_at) {
        entries.push({ title: row.title, text: kind + ": відмітку знято", at: row.revoked_at });
    }
    return entries;
}

function taskEntry(row) {
    const next = TASK_STATUS_LABELS[row.new_status] || row.new_status;
    const text = row.old_status
        ? "Завдання: " + (TASK_STATUS_LABELS[row.old_status] || row.old_status) + " → " + next
        : "Завдання створено: " + next;
    return { title: row.title, text: text + (row.deleted_at ? " (видалене)" : ""), at: row.changed_at };
}

export async function showHistory(params) {
    const screen = beginScreen();
    setTitle("Історія");
    showLoading();

    let entries;
    try {
        const result = await Promise.all([
            progress.history(params.planId),
            progress.taskHistory(params.planId)
        ]);
        entries = result[0].flatMap(completionEntries).concat(result[1].map(taskEntry));
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showHistory(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    if (entries.length === 0) {
        render(emptyHtml(ICONS.calendar, "Історія порожня", "Тут з'являться відмітки та зміни статусів."));
        return;
    }
    entries.sort(function (a, b) { return new Date(b.at) - new Date(a.at); });
    render('<div class="day-items">' + entries.map(entryHtml).join("") + "</div>");
}
