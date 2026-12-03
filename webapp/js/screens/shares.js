/* Посилання на свою статистику: #/analytics/shares. */

import { analytics, planning } from "../api.js";
import { escapeHtml } from "../format.js";
import { copyAppLink, linkConfigured, shareAppLink } from "../links.js";
import {
    beginScreen, confirmDialog, friendlyError, haptic, isCurrent, render, setBusy,
    setTitle, showError, showLoading, showToast
} from "../ui.js";

/* Префікс відрізняє посилання на статистику від запрошення до плану (див. app.js) */
const START_PREFIX = "stats-";
const SHARE_PERIOD_LABELS = { week: "Поточний тиждень", month: "Поточний місяць", all: "Увесь час" };

function formatUntil(iso) {
    return new Date(iso).toLocaleDateString("uk-UA", { day: "numeric", month: "long" });
}

function share(token) {
    if (!linkConfigured()) return showToast("Посилання ще не налаштовано");
    shareAppLink(START_PREFIX + token, "Моя статистика навчання в Proactive Ed");
}

function shareHtml(item, plans) {
    const plan = plans.find(function (p) { return p.plan_id === item.plan_id; });
    const scope = item.plan_id === null
        ? "Усі мої плани" + (item.include_personal ? " та особисті завдання" : "")
        : "План: " + (plan ? plan.title : "видалений");
    const token = escapeHtml(item.token);
    return `<div class="member invite">
        <div class="member-info">
            <span class="member-name">${escapeHtml(scope)}</span>
            <span class="item-meta">${escapeHtml(SHARE_PERIOD_LABELS[item.period] || item.period)} · діє до ${escapeHtml(formatUntil(item.expires_at))}</span>
        </div>
        <div class="member-actions">
            <button class="main-button share-send" type="button" data-token="${token}">Поділитися</button>
            <button class="secondary-button share-copy" type="button" data-token="${token}">Копіювати</button>
            <a class="secondary-button share-preview" href="#/shared/${token}">Що побачить отримувач</a>
            <button class="danger-button share-revoke" type="button" data-id="${item.share_id}">Відкликати</button>
        </div>
    </div>`;
}

function pageHtml(plans, shares) {
    const planOptions = plans.map(function (plan) {
        return `<option value="${plan.plan_id}">${escapeHtml(plan.title)}</option>`;
    }).join("");
    const periodOptions = Object.keys(SHARE_PERIOD_LABELS).map(function (key) {
        return `<option value="${key}">${SHARE_PERIOD_LABELS[key]}</option>`;
    }).join("");

    return `<p class="field-hint">Отримувач бачить лише цифри та графіки, без назв завдань; назви планів і ваше ім'я видно.
            Статистика оновлюється, посилання діє 30 днів і його можна відкликати.</p>
        <h3 class="section-title">Нове посилання</h3>
        <form class="form" id="shareForm" novalidate>
            <label class="field-label" for="sharePlan">Що показати</label>
            <select class="field-input" id="sharePlan"><option value="">Усі мої плани</option>${planOptions}</select>
            <label class="field-label" for="sharePeriod">За який період</label>
            <select class="field-input" id="sharePeriod">${periodOptions}</select>
            <label class="checkbox-row" id="personalRow">
                <input type="checkbox" id="sharePersonal"> <span>Враховувати особисті завдання</span>
            </label>
            <button class="main-button" id="createShare" type="submit">Створити посилання</button>
        </form>
        <h3 class="section-title">Активні посилання</h3>
        ${shares.length
            ? `<div class="member-list">${shares.map(function (item) { return shareHtml(item, plans); }).join("")}</div>`
            : '<p class="field-hint">Активних посилань немає.</p>'}`;
}

export async function showShares() {
    const screen = beginScreen();
    setTitle("Поділитися статистикою");
    showLoading();

    let plans, shares;
    try {
        const result = await Promise.all([planning.listPlans(), analytics.listShares()]);
        plans = result[0].filter(function (plan) { return plan.role === "owner"; });
        shares = result[1];
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), showShares);
        return;
    }
    if (!isCurrent(screen)) return;

    const view = render(pageHtml(plans, shares));
    const find = function (id) { return view.querySelector("#" + id); };
    const planSelect = find("sharePlan");

    planSelect.addEventListener("change", function () {
        find("personalRow").hidden = !!planSelect.value;
    });

    find("shareForm").addEventListener("submit", async function (event) {
        event.preventDefault();
        const planId = Number(planSelect.value) || null;
        const button = find("createShare");
        setBusy([button], true);
        let created;
        try {
            created = await analytics.createShare({
                plan_id: planId,
                period: find("sharePeriod").value,
                include_personal: !planId && find("sharePersonal").checked
            });
        } catch (error) {
            if (!isCurrent(screen)) return;
            haptic("error");
            showToast(friendlyError(error));
            setBusy([button], false);
            return;
        }
        haptic("success");
        if (!isCurrent(screen)) return;
        await showShares();
        share(created.token);
    });

    view.querySelectorAll(".share-send").forEach(function (button) {
        button.addEventListener("click", function () { share(button.dataset.token); });
    });

    view.querySelectorAll(".share-copy").forEach(function (button) {
        button.addEventListener("click", function () {
            if (!linkConfigured()) return showToast("Посилання ще не налаштовано");
            copyAppLink(START_PREFIX + button.dataset.token);
        });
    });

    view.querySelectorAll(".share-revoke").forEach(function (button) {
        button.addEventListener("click", async function () {
            const ok = await confirmDialog("Відкликати посилання? Воно перестане працювати.");
            if (!ok || !isCurrent(screen)) return;
            setBusy([button], true);
            try {
                await analytics.revokeShare(Number(button.dataset.id));
                haptic("success");
                showToast("Посилання відкликано");
            } catch (error) {
                if (!isCurrent(screen)) return;
                haptic("error");
                showToast(friendlyError(error));
            }
            if (isCurrent(screen)) showShares();
        });
    });
}
