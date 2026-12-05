/* Екран коментарів плану: #/plan/5/comments. */

import { planning } from "../api.js";
import { mountComments } from "../comments.js";
import { escapeHtml } from "../format.js";
import {
    beginScreen, friendlyError, isCurrent, render, setTitle, showError, showLoading
} from "../ui.js";

export async function showComments(params) {
    const screen = beginScreen();
    setTitle("Коментарі");
    showLoading();

    let plan;
    try {
        plan = await planning.getPlan(params.planId);
    } catch (error) {
        if (!isCurrent(screen)) return;
        showError(friendlyError(error), function () { showComments(params); });
        return;
    }
    if (!isCurrent(screen)) return;

    render(`
        <p class="plan-description">${escapeHtml(plan.title)}</p>
        <div id="commentsBox"></div>
    `);
    await mountComments("plan", plan.plan_id, screen, plan.role);
}
