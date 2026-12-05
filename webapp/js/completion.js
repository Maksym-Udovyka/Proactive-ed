/* Блок відмітки «виконано» на екранах заняття та події. */

import { progress } from "./api.js";
import {
    MINUTES_ERROR, escapeHtml, formatDateTime, formatDuration, parseMinutes
} from "./format.js";
import { friendlyError, haptic, isCurrent, showToast } from "./ui.js";

const HINTS = {
    session: "Позначити можна після початку заняття.",
    event: "Іспит і контрольну можна позначити лише з їхньої дати."
};

/* Поле фактичного часу заняття */
function minutesField(value) {
    return `<label class="field-label" for="actualMinutes">Фактичний час, хв</label>
        <input class="field-input" id="actualMinutes" type="number" inputmode="numeric"
            min="1" max="1440" step="1" value="${escapeHtml(value)}">`;
}

/* plannedMinutes потрібен лише для занять */
export async function mountCompletion(kind, id, screen, plannedMinutes) {
    const box = document.getElementById("completionBox");
    if (!box) return;

    function alive() { return isCurrent(screen) && box.isConnected; }

    function draw(state, errorMessage) {
        let text;
        let button = "";
        let field = "";
        const timed = kind === "session";
        if (!state) {
            text = "Відмітку не вдалося завантажити.";
            button = '<button class="secondary-button" type="button" data-action="reload">Спробувати ще раз</button>';
        } else if (state.completed) {
            text = "✓ Виконано. Позначено " + formatDateTime(state.completion.completed_at) + ".";
            if (timed) {
                const minutes = state.completion.actual_minutes || state.completion.planned_minutes;
                if (state.can_edit) {
                    field = minutesField(minutes);
                    button = '<button class="secondary-button" type="button" data-action="time">Зберегти час</button>';
                } else {
                    text += " Фактичний час: " + formatDuration(minutes) + ".";
                }
            }
            if (state.can_edit) button += '<button class="secondary-button" type="button" data-action="unmark">Зняти відмітку</button>';
        } else {
            text = state.available || !state.can_edit ? "Ще не виконано." : HINTS[kind];
            if (state.can_edit && state.available) {
                if (timed) field = minutesField(plannedMinutes || "");
                button = '<button class="main-button" type="button" data-action="mark">Позначити виконаним</button>';
            }
        }
        box.innerHTML = `<div class="completion-box">
            <p class="item-title">${escapeHtml(text)}</p>
            ${field}
            <p class="field-error" role="alert"${errorMessage ? "" : " hidden"}>${escapeHtml(errorMessage || "")}</p>
            ${button}
        </div>`;
        box.querySelectorAll("button").forEach(function (control) {
            control.addEventListener("click", function () { act(control); });
        });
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

    const DONE_TEXT = { mark: "Позначено виконаним", time: "Час збережено", unmark: "Відмітку знято" };

    async function act(control) {
        const action = control.dataset.action;
        const input = box.querySelector("#actualMinutes");
        let minutes;
        if (input && action !== "unmark") {
            minutes = parseMinutes(input.value);
            if (!minutes) {
                const error = box.querySelector(".field-error");
                error.textContent = MINUTES_ERROR;
                error.hidden = false;
                haptic("error");
                input.focus();
                return;
            }
        }
        const buttons = box.querySelectorAll("button");
        buttons.forEach(function (button) { button.disabled = true; });
        if (action === "reload") return load();
        try {
            if (action === "mark") await progress.mark(kind, id, minutes);
            else if (action === "time") await progress.setActualMinutes(id, minutes);
            else await progress.unmark(kind, id);
            haptic("success");
            showToast(DONE_TEXT[action]);
            await load();
        } catch (error) {
            haptic("error");
            await load(friendlyError(error));
        }
    }

    await load();
}
