/* Посилання на міні-застосунок у Telegram: поширення та копіювання. */

import { haptic, showToast } from "./ui.js";

const tg = window.Telegram && window.Telegram.WebApp;

/* Заповніть після /newapp у BotFather:
   посилання матиме вигляд https://t.me/<BOT_USERNAME>/<APP_SHORT_NAME>?startapp=<параметр> */
const BOT_USERNAME = "proactive_ed_bot";
const APP_SHORT_NAME = "app";

export function linkConfigured() {
    return !!(BOT_USERNAME && APP_SHORT_NAME);
}

function appLink(param) {
    return "https://t.me/" + BOT_USERNAME + "/" + APP_SHORT_NAME +
        "?startapp=" + encodeURIComponent(param);
}

export function shareAppLink(param, text) {
    const url = "https://t.me/share/url?url=" + encodeURIComponent(appLink(param)) +
        "&text=" + encodeURIComponent(text);
    if (tg && tg.openTelegramLink) tg.openTelegramLink(url);
    else window.open(url, "_blank");
}

export async function copyAppLink(param) {
    try {
        await navigator.clipboard.writeText(appLink(param));
        haptic("success");
        showToast("Посилання скопійовано");
    } catch (e) {
        showToast("Не вдалося скопіювати. Скористайтеся кнопкою «Поділитися».");
    }
}
