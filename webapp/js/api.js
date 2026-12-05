/* Запити до сервера: вхід через Telegram і робота з сервісами planning, progress та analytics.
   Токен спільний із головною сторінкою (app.js): ключ proactive-ed-token у localStorage. */

const AUTH_API = "/api/auth/v1";
const PLANNING_API = "/api/planning/v1";
const PROGRESS_API = "/api/progress/v1";
const ANALYTICS_API = "/api/analytics/v1";
const TOKEN_KEY = "proactive-ed-token";

const tg = window.Telegram && window.Telegram.WebApp;

export class ApiError extends Error {
    constructor(status, message) {
        super(message);
        this.status = status;
    }
}

export function isInTelegram() {
    return !!(tg && tg.initData);
}

function readToken() {
    try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
}

function saveToken(value) {
    try { localStorage.setItem(TOKEN_KEY, value); } catch { /* сховище недоступне */ }
}

let token = readToken();
let loginPromise = null;

async function readJson(res) {
    try { return await res.json(); } catch { return {}; }
}

/* Вхід через initData. Паралельні виклики об'єднуються в один запит. */
export function login() {
    if (!isInTelegram()) {
        return Promise.reject(new ApiError(0, "Відкрийте застосунок у Telegram"));
    }
    if (!loginPromise) {
        loginPromise = (async () => {
            let res;
            try {
                res = await fetch(AUTH_API + "/telegram-login", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "ngrok-skip-browser-warning": "true"
                    },
                    body: JSON.stringify({ initData: tg.initData })
                });
            } catch {
                throw new ApiError(0, "Немає зв'язку з сервером");
            }
            const data = await readJson(res);
            if (!res.ok || !data.token) {
                throw new ApiError(res.status, data.error || "Помилка входу (" + res.status + ")");
            }
            token = data.token;
            saveToken(token);
            return token;
        })().finally(() => { loginPromise = null; });
    }
    return loginPromise;
}

async function request(method, path, body, retry = true, base = PLANNING_API) {
    if (!token) await login();

    let res;
    try {
        const headers = {
            "Authorization": "Bearer " + token,
            "ngrok-skip-browser-warning": "true"
        };
        if (body !== undefined) headers["Content-Type"] = "application/json";
        res = await fetch(base + path, {
            method,
            headers,
            body: body !== undefined ? JSON.stringify(body) : undefined
        });
    } catch {
        throw new ApiError(0, "Немає зв'язку з сервером");
    }

    // Токен прострочений: входимо ще раз і повторюємо запит один раз
    if (res.status === 401 && retry) {
        token = null;
        await login();
        return request(method, path, body, false, base);
    }

    if (res.status === 204) return null;

    const data = await readJson(res);
    if (!res.ok) {
        throw new ApiError(res.status, data.error || "Помилка (" + res.status + ")");
    }
    return data;
}

export const planning = {
    /* плани */
    listPlans: () => request("GET", "/plans?limit=100"),
    getPlan: (id) => request("GET", `/plans/${id}`),
    createPlan: (data) => request("POST", "/plans", data),
    updatePlan: (id, data) => request("PATCH", `/plans/${id}`, data),
    deletePlan: (id) => request("DELETE", `/plans/${id}`),
    timeline: (planId) => request("GET", `/plans/${planId}/timeline`),

    /* сесії */
    listSessions: (planId) => request("GET", `/plans/${planId}/sessions`),
    createSession: (planId, data) => request("POST", `/plans/${planId}/sessions`, data),
    getSession: (id) => request("GET", `/sessions/${id}`),
    updateSession: (id, data) => request("PATCH", `/sessions/${id}`, data),
    deleteSession: (id) => request("DELETE", `/sessions/${id}`),

    /* події */
    listEvents: (planId) => request("GET", `/plans/${planId}/events`),
    createEvent: (planId, data) => request("POST", `/plans/${planId}/events`, data),
    getEvent: (id) => request("GET", `/events/${id}`),
    updateEvent: (id, data) => request("PATCH", `/events/${id}`, data),
    deleteEvent: (id) => request("DELETE", `/events/${id}`),

    /* коментарі; kind: "plan" | "session" | "event" */
    listComments: (kind, id) => request("GET", `/${kind}s/${id}/comments`),
    createComment: (kind, id, body, parentId) => request("POST", `/${kind}s/${id}/comments`,
        parentId ? { body: body, parent_id: parentId } : { body: body }),
    deleteComment: (id) => request("DELETE", `/comments/${id}`),

    /* учасники (НОВЕ) */
    listMembers: (planId) => request("GET", `/plans/${planId}/members`),
    updateMemberRole: (planId, userId, role) =>
        request("PATCH", `/plans/${planId}/members/${userId}`, { role: role }),
    removeMember: (planId, userId) =>
        request("DELETE", `/plans/${planId}/members/${userId}`),
    leavePlan: (planId) => request("DELETE", `/plans/${planId}/membership`),

    /* запрошення (НОВЕ) */
    listInvites: (planId) => request("GET", `/plans/${planId}/invites`),
    createInvite: (planId, role) =>
        request("POST", `/plans/${planId}/invites`, { role: role }),
    revokeInvite: (planId, inviteId) =>
        request("DELETE", `/plans/${planId}/invites/${inviteId}`),
    getInvite: (token) => request("GET", `/invites/${encodeURIComponent(token)}`),
    acceptInvite: (token) =>
        request("POST", `/invites/${encodeURIComponent(token)}/accept`)
};

/* ---------- сервіс прогресу ---------- */

const call = (method, path, body) => request(method, path, body, true, PROGRESS_API);

/* kind: "session" | "event" */
const completionPath = (kind, id) => `/${kind}s/${id}/completion`;

export const progress = {
    summary: () => call("GET", "/summary"),
    plan: (planId) => call("GET", `/plans/${planId}/progress`),
    history: (planId) => call("GET", `/plans/${planId}/history?limit=100`),
    taskHistory: (planId) => call("GET", `/plans/${planId}/task-history?limit=100`),

    /* відмітки */
    getCompletion: (kind, id) => call("GET", completionPath(kind, id)),
    /* minutes необов'язковий і є лише в занять; без нього пишеться планова тривалість */
    mark: (kind, id, minutes) => call("POST", completionPath(kind, id),
        minutes ? { actual_minutes: minutes } : undefined),
    setActualMinutes: (id, minutes) =>
        call("PATCH", completionPath("session", id), { actual_minutes: minutes }),
    unmark: (kind, id) => call("DELETE", completionPath(kind, id)),

    /* завдання */
    allTasks: () => call("GET", "/tasks"),
    createPersonalTask: (data) => call("POST", "/tasks", data),
    listTasks: (planId) => call("GET", `/plans/${planId}/tasks`),
    createTask: (planId, data) => call("POST", `/plans/${planId}/tasks`, data),
    getTask: (id) => call("GET", `/tasks/${id}`),
    updateTask: (id, data) => call("PATCH", `/tasks/${id}`, data),
    deleteTask: (id) => call("DELETE", `/tasks/${id}`),
    getTaskHistory: (id) => call("GET", `/tasks/${id}/history?limit=100`),

    /* цілі */
    listGoals: (planId) => call("GET", `/plans/${planId}/goals`),
    createGoal: (planId, data) => call("POST", `/plans/${planId}/goals`, data),
    getGoal: (id) => call("GET", `/goals/${id}`),
    updateGoal: (id, data) => call("PATCH", `/goals/${id}`, data),
    deleteGoal: (id) => call("DELETE", `/goals/${id}`)
};

/* ---------- сервіс аналітики ---------- */

const report = (method, path, body) => request(method, path, body, true, ANALYTICS_API);

const withQuery = (path, query) => {
    const text = new URLSearchParams(query).toString();
    return text ? path + "?" + text : path;
};

export const analytics = {
    /* query: { period, date, from, to, plan_id } */
    statistics: (query) => report("GET", withQuery("/statistics", query)),
    dynamics: (query) => report("GET", withQuery("/dynamics", query)),
    insights: (query) => report("GET", withQuery("/insights", query)),

    /* посилання на свою статистику */
    listShares: () => report("GET", "/shares"),
    createShare: (data) => report("POST", "/shares", data),
    revokeShare: (id) => report("DELETE", `/shares/${id}`),
    shared: (token) => report("GET", `/shared/${encodeURIComponent(token)}`)
};
