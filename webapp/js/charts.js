/* Графіки на чистому SVG. Усюди одна пара позначок: план - контур, факт - заливка,
   тому ряди розрізняються не лише кольором. */

import { escapeHtml, formatDuration, parseDateOnly } from "./format.js";

export const LEGEND_HTML = `<p class="legend">
    <span class="legend-item"><span class="legend-key legend-planned"></span>План занять</span>
    <span class="legend-item"><span class="legend-key legend-actual"></span>Факт</span>
</p>`;

function shortDate(key) {
    return parseDateOnly(key).toLocaleDateString("uk-UA", { day: "2-digit", month: "2-digit" });
}

/* Крок сітки у хвилинах: щонайбільше чотири поділки */
function gridStep(max) {
    const steps = [15, 30, 60, 120, 180, 300, 600, 900, 1200, 1800, 3000, 6000];
    return steps.find(function (step) { return max / step <= 4; }) || Math.ceil(max / 4);
}

function axisLabel(minutes, step) {
    if (!minutes) return "0";
    return step < 60 ? minutes + " хв" : minutes / 60 + " год";
}

/* Стовпчик із заокругленим верхом, що стоїть на осі */
function columnPath(x, bottom, width, height) {
    const r = Math.min(3, width / 2, height);
    const top = bottom - height;
    return `M${x} ${bottom}V${top + r}Q${x} ${top} ${x + r} ${top}H${x + width - r}` +
        `Q${x + width} ${top} ${x + width} ${top + r}V${bottom}Z`;
}

export function weekText(week) {
    return shortDate(week.from) + "–" + shortDate(week.to) +
        ": факт " + formatDuration(week.actual_minutes) +
        ", план " + formatDuration(week.planned_minutes) +
        " · занять " + week.sessions_done + " з " + week.sessions_total +
        " · завдань " + week.tasks_done;
}

/* Стовпчики «план і факт» за тижнями. Подробиці тижня показує bindWeekChart. */
export function weeklyChartHtml(weeks) {
    const max = Math.max(...weeks.map(function (w) {
        return Math.max(w.planned_minutes, w.actual_minutes);
    }));
    if (!max) return '<p class="field-hint">За ці тижні ще немає ні занять, ні витраченого часу.</p>';

    const left = 42, right = 318, top = 8, bottom = 132;
    const step = gridStep(max);
    const limit = Math.ceil(max / step) * step;
    const height = function (minutes) { return minutes / limit * (bottom - top); };
    const slot = (right - left) / weeks.length;
    const bar = Math.min(13, (slot - 8) / 2);

    let grid = "";
    for (let value = 0; value <= limit; value += step) {
        const y = bottom - height(value);
        grid += `<line class="chart-grid" x1="${left}" x2="${right}" y1="${y}" y2="${y}"/>
            <text x="${left - 5}" y="${y + 3}" text-anchor="end">${axisLabel(value, step)}</text>`;
    }

    const groups = weeks.map(function (week, index) {
        const x = left + slot * index;
        const first = x + (slot - bar * 2 - 2) / 2;
        const planned = week.planned_minutes
            ? `<path class="bar-planned" d="${columnPath(first, bottom, bar, height(week.planned_minutes))}"/>` : "";
        const actual = week.actual_minutes
            ? `<path class="bar-actual" d="${columnPath(first + bar + 2, bottom, bar, height(week.actual_minutes))}"/>` : "";
        return `<g class="week" data-index="${index}" tabindex="0" role="button"
                aria-label="${escapeHtml(weekText(week))}">
            <rect class="week-hit" x="${x}" y="${top}" width="${slot}" height="${bottom - top + 18}" rx="4"/>
            ${planned}${actual}
            <text x="${x + slot / 2}" y="${bottom + 14}" text-anchor="middle">${shortDate(week.from)}</text>
        </g>`;
    }).join("");

    return `${LEGEND_HTML}
        <svg class="chart" viewBox="0 0 320 152" role="group" aria-label="Час за тижнями">${grid}${groups}</svg>
        <p class="readout" id="weekReadout" aria-live="polite"></p>`;
}

export function bindWeekChart(root, weeks) {
    const readout = root.querySelector("#weekReadout");
    if (!readout) return;
    const groups = root.querySelectorAll(".week");
    function select(index) {
        groups.forEach(function (group, i) { group.classList.toggle("week-active", i === index); });
        readout.textContent = weekText(weeks[index]);
    }
    groups.forEach(function (group, index) {
        ["click", "mouseenter", "focus"].forEach(function (name) {
            group.addEventListener(name, function () { select(index); });
        });
    });
    select(weeks.length - 1);
}

function percentOf(value, max) {
    return Math.round(value * 1000 / max) / 10;
}

/* Горизонтальні смуги. rows: [{ label, planned, actual }] у хвилинах */
export function compareBarsHtml(rows) {
    const visible = rows.filter(function (row) { return row.planned || row.actual; });
    if (!visible.length) return '<p class="field-hint">За цей період даних немає.</p>';
    const max = Math.max(...visible.map(function (row) { return Math.max(row.planned, row.actual); }));

    return LEGEND_HTML + visible.map(function (row) {
        const text = "факт " + formatDuration(row.actual) + ", план " + formatDuration(row.planned);
        return `<div class="compare">
            <span class="compare-label">${escapeHtml(row.label)}</span>
            <span class="item-meta">${escapeHtml(text)}</span>
            <svg class="compare-bar" width="100%" height="16" aria-hidden="true">
                ${row.planned ? `<rect class="bar-planned" x="0.75" y="1" height="14" rx="4" width="${percentOf(row.planned, max)}%"/>` : ""}
                ${row.actual ? `<rect class="bar-actual" x="0.75" y="4" height="8" rx="3" width="${percentOf(row.actual, max)}%"/>` : ""}
            </svg>
        </div>`;
    }).join("");
}

export function weeksTableHtml(weeks) {
    const rows = weeks.map(function (week) {
        return `<tr><th scope="row">${shortDate(week.from)}</th>
            <td>${formatDuration(week.planned_minutes)}</td>
            <td>${formatDuration(week.actual_minutes)}</td>
            <td>${week.sessions_done}/${week.sessions_total}</td>
            <td>${week.tasks_done}</td></tr>`;
    }).join("");
    return `<details class="table-view"><summary>Таблиця за тижнями</summary>
        <div class="table-scroll"><table class="data-table">
            <thead><tr><th scope="col">Тиждень з</th><th scope="col">План</th><th scope="col">Факт</th>
                <th scope="col">Заняття</th><th scope="col">Завдання</th></tr></thead>
            <tbody>${rows}</tbody>
        </table></div></details>`;
}
