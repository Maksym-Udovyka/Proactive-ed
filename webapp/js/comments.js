/* Блок коментарів: список, новий коментар, відповідь власника, видалення.
   kind: "plan" | "session" | "event". Права остаточно перевіряє сервер. */

import { planning } from "./api.js";
import { escapeHtml, formatDateTime } from "./format.js";
import { confirmDialog, friendlyError, haptic, isCurrent, showToast } from "./ui.js";

const MAX_LENGTH = 1000;

function formHtml(name, label, button, value, cancel) {
    return `<form class="form comment-form" data-form="${name}" novalidate>
        <textarea class="field-input" maxlength="${MAX_LENGTH}" aria-label="${label}"
            placeholder="${label}">${escapeHtml(value)}</textarea>
        <p class="field-error" role="alert" hidden></p>
        <button class="main-button" type="submit">${button}</button>
        ${cancel ? '<button class="secondary-button" type="button" data-action="cancel">Скасувати</button>' : ""}
    </form>`;
}

function commentHtml(comment, canReply) {
    const actions =
        (canReply ? `<button class="text-button" type="button" data-action="reply" data-id="${comment.comment_id}">Відповісти</button>` : "") +
        (comment.can_delete ? `<button class="text-button comment-delete" type="button" data-action="delete" data-id="${comment.comment_id}">Видалити</button>` : "");
    return `<article class="comment${comment.parent_id ? " comment-reply" : ""}">
        <div class="comment-head">
            <span class="comment-author">${escapeHtml(comment.author_name)}</span>
            ${comment.author_is_owner ? '<span class="badge badge-owner">Власник</span>' : ""}
        </div>
        <p class="comment-body">${escapeHtml(comment.body)}</p>
        <span class="item-meta">${escapeHtml(formatDateTime(comment.created_at))}</span>
        ${actions ? `<div class="comment-actions">${actions}</div>` : ""}
    </article>`;
}

export async function mountComments(kind, id, screen, role) {
    const box = document.getElementById("commentsBox");
    if (!box) return;

    const isOwner = role === "owner";
    const canWrite = isOwner || role === "commenter";
    let comments = null;
    let replyTo = null;
    let busy = false;
    const drafts = { new: "", reply: "" };

    function alive() { return isCurrent(screen) && box.isConnected; }

    function threadHtml(comment) {
        const replies = comments.filter(function (item) { return item.parent_id === comment.comment_id; });
        return '<div class="comment-thread">' +
            commentHtml(comment, isOwner) +
            replies.map(function (item) { return commentHtml(item, false); }).join("") +
            (replyTo === comment.comment_id
                ? '<div class="comment-reply">' + formHtml("reply", "Ваша відповідь", "Відповісти", drafts.reply, true) + "</div>"
                : "") +
            "</div>";
    }

    function draw() {
        const roots = comments.filter(function (item) { return !item.parent_id; });
        box.innerHTML =
            (roots.length
                ? roots.map(threadHtml).join("")
                : '<p class="readonly-note">Коментарів ще немає.</p>') +
            (canWrite
                ? formHtml("new", "Ваш коментар", "Надіслати", drafts.new, false)
                : '<p class="readonly-note">Ви можете лише читати коментарі.</p>');
        bind();
    }

    function drawFailure(message) {
        box.innerHTML = `<p class="readonly-note" role="alert">${escapeHtml(message)}</p>
            <button class="secondary-button" type="button" id="commentsRetry">Спробувати ще раз</button>`;
        box.querySelector("#commentsRetry").addEventListener("click", load);
    }

    async function load() {
        let result;
        try {
            result = await planning.listComments(kind, id);
        } catch (error) {
            if (!alive()) return;
            if (comments) showToast(friendlyError(error));
            else drawFailure(friendlyError(error));
            return;
        }
        if (!alive()) return;
        comments = result;
        if (!comments.some(function (item) { return item.comment_id === replyTo; })) replyTo = null;
        draw();
    }

    function setDisabled(value) {
        busy = value;
        box.querySelectorAll("button").forEach(function (button) { button.disabled = value; });
    }

    async function send(form) {
        if (busy) return;
        const name = form.dataset.form;
        const text = drafts[name].trim();
        if (!text) {
            const error = form.querySelector(".field-error");
            error.textContent = "Напишіть текст коментаря.";
            error.hidden = false;
            haptic("error");
            form.querySelector("textarea").focus();
            return;
        }
        const parentId = name === "reply" ? replyTo : null;
        setDisabled(true);
        try {
            await planning.createComment(kind, id, text, parentId);
        } catch (error) {
            haptic("error");
            if (!alive()) return;
            setDisabled(false);
            showToast(friendlyError(error));
            if (error.status === 403 || error.status === 404) await load();
            return;
        }
        haptic("success");
        drafts[name] = "";
        if (name === "reply") replyTo = null;
        busy = false;
        await load();
    }

    async function remove(commentId) {
        if (busy) return;
        const hasReplies = comments.some(function (item) { return item.parent_id === commentId; });
        const ok = await confirmDialog(hasReplies ? "Видалити коментар разом із відповідями?" : "Видалити коментар?");
        if (!ok || !alive()) return;
        setDisabled(true);
        try {
            await planning.deleteComment(commentId);
            haptic("success");
        } catch (error) {
            haptic("error");
            if (alive()) showToast(friendlyError(error));
        }
        busy = false;
        await load();
    }

    function bind() {
        box.querySelectorAll("form").forEach(function (form) {
            form.querySelector("textarea").addEventListener("input", function (event) {
                drafts[form.dataset.form] = event.target.value;
            });
            form.addEventListener("submit", function (event) {
                event.preventDefault();
                send(form);
            });
        });
        box.querySelectorAll("[data-action]").forEach(function (button) {
            button.addEventListener("click", function () {
                const action = button.dataset.action;
                if (action === "delete") return remove(Number(button.dataset.id));
                replyTo = action === "reply" ? Number(button.dataset.id) : null;
                drafts.reply = "";
                draw();
                const field = box.querySelector('[data-form="reply"] textarea');
                if (field) field.focus();
            });
        });
    }

    box.innerHTML = '<div class="view-center"><div class="spinner" aria-hidden="true"></div></div>';
    await load();
}
