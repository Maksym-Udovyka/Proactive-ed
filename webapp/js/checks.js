/* Кружок відмітки «виконано» поруч із рядком списку. */

import { escapeHtml } from "./format.js";

/* options: kind, id, done, disabled (немає прав), dimmed (ще рано) */
export function checkRow(itemHtml, options) {
    const label = (options.done ? "Зняти відмітку: " : "Позначити виконаним: ") + options.title;
    return `<div class="check-row">
        <button class="check${options.dimmed ? " check-dimmed" : ""}" type="button" role="checkbox"
            aria-checked="${options.done}" aria-label="${escapeHtml(label)}"
            data-kind="${options.kind}" data-id="${options.id}"${options.disabled ? " disabled" : ""}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6.5 12.5 3.7 3.7 7.3-8"/></svg>
        </button>
        ${itemHtml}
    </div>`;
}

/* onToggle(kind, id, wasDone) повертає проміс; поки він триває, кружок заблоковано */
export function bindChecks(onToggle) {
    document.querySelectorAll(".check").forEach(function (button) {
        button.addEventListener("click", async function () {
            button.disabled = true;
            await onToggle(button.dataset.kind, Number(button.dataset.id),
                button.getAttribute("aria-checked") === "true");
            button.disabled = false;
        });
    });
}
