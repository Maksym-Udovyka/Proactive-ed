/* Блок відмітки «виконано» на екранах заняття та події. */

import { progress } from "./api.js";
import { escapeHtml, formatDateTime } from "./format.js";
import { friendlyError, haptic, isCurrent, showToast } from "./ui.js";

const HINTS = {
    session: "Позначити можна після початку заняття.",
    event: "Іспит і контрольну можна позначити лише з їхньої дати."
};

export async function mountCompletion(kind, id, screen) {
    const box = document.getElementById("completionBox");
    if (!box) return;

    function alive() { return isCurrent(screen) && box.isConnected; }

    function draw(state, errorMessage) {
        let text;
        let button = "";
        if (!state) {
            text = "Відмітку не вдалося завантажити.";
            button = '<button class="secondary-button" type="button" data-action="reload">Спробувати ще раз</button>';
        } else if (state.completed) {
            text = "✓ Виконано. Позначено " + formatDateTime(state.completion.completed_at) + ".";
            if (state.can_edit) button = '<button class="secondary-button" type="button" data-action="unmark">Зняти відмітку</button>';
        } else {
            text = state.available ? "Ще не виконано." : HINTS[kind];
            if (state.can_edit && state.available) button = '<button class="main-button" type="button" data-action="mark">Позначити виконаним</button>';
        }
        box.innerHTML = `<div class="completion-box">
            <p class="item-title">${escapeHtml(text)}</p>
            ${errorMessage ? `<p class="field-error" role="alert">${escapeHtml(errorMessage)}</p>` : ""}
            ${button}
        </div>`;
        const control = box.querySelector("button");
        if (control) control.addEventListener("click", function () { act(control, state); });
    }

    async function load(errorMessage) {
        let state = null;
        try {
            state = await progress.getCompletion(kind, id);
        } catch (error) {
            errorMessage = errorMessage || friendlyError(error);
        }
        if (alive()) draw(state, errorMessage);
    }

    async function act(control, state) {
        const action = control.dataset.action;
        control.disabled = true;
        if (action === "reload") return load();
        try {
            if (action === "mark") await progress.mark(kind, id);
            else await progress.unmark(kind, id);
            haptic("success");
            showToast(action === "mark" ? "Позначено виконаним" : "Відмітку знято");
            await load();
        } catch (error) {
            haptic("error");
            await load(friendlyError(error));
        }
    }

    await load();
}
