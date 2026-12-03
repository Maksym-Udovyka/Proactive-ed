/* Спільні елементи екранів прогресу. */

import { escapeHtml } from "./format.js";

export function barHtml(percent) {
    const value = Math.max(0, Math.min(100, Number(percent) || 0));
    return `<span class="progress-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${value}">
        <span class="progress-fill" style="width:${value}%"></span>
    </span>`;
}

/* Картка «назва, значення, смуга, пояснення». href необов'язковий. */
export function progressCard(title, value, percent, note, href) {
    const tag = href ? "a" : "div";
    return `<${tag} class="progress-card"${href ? ` href="${href}"` : ""}>
        <span class="progress-head"><span>${escapeHtml(title)}</span><span>${escapeHtml(value)}</span></span>
        ${barHtml(percent)}
        ${note ? `<span class="item-meta">${escapeHtml(note)}</span>` : ""}
    </${tag}>`;
}
