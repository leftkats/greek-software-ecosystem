/**
 * Filter resources.html by text and category.
 * Category sections hide when none of their rows match.
 */
(function () {
    const input = document.getElementById("res-filter-input");
    const root = document.getElementById("res-groups");
    if (!input || !root) {
        return;
    }

    const rows = Array.from(root.querySelectorAll("tr.agtj-res-row"));
    const groups = Array.from(root.querySelectorAll(".res-group"));
    const cats = Array.from(document.querySelectorAll(".res-cat"));
    const total = rows.length;
    const countEl = document.getElementById("res-filter-hint");
    const emptyEl = document.getElementById("res-empty");
    const DEBOUNCE_MS = 160;

    let debounceTimer = null;
    let category = "";

    function applyFilter() {
        const q = input.value.trim().toLowerCase();
        let visible = 0;
        for (let i = 0; i < rows.length; i++) {
            const tr = rows[i];
            const group = tr.closest(".res-group");
            const inCategory = !category || (group && group.dataset.category === category);
            const hay = tr.dataset.search || "";
            const show = inCategory && (!q || hay.includes(q));
            tr.hidden = !show;
            if (show) {
                visible += 1;
            }
        }
        for (let i = 0; i < groups.length; i++) {
            const group = groups[i];
            group.hidden = !group.querySelector("tr.agtj-res-row:not([hidden])");
        }
        if (countEl) {
            countEl.textContent = q || category ? "Showing " + visible + " of " + total : total + " links";
        }
        if (emptyEl) {
            emptyEl.hidden = visible !== 0;
        }
    }

    function setCategory(next) {
        category = next || "";
        for (let i = 0; i < cats.length; i++) {
            const on = (cats[i].dataset.category || "") === category;
            cats[i].classList.toggle("is-active", on);
            cats[i].setAttribute("aria-pressed", on ? "true" : "false");
        }
        applyFilter();
    }

    function scheduleFilter() {
        if (debounceTimer !== null) {
            clearTimeout(debounceTimer);
        }
        debounceTimer = setTimeout(function () {
            debounceTimer = null;
            applyFilter();
        }, DEBOUNCE_MS);
    }

    for (let i = 0; i < cats.length; i++) {
        cats[i].addEventListener("click", function () {
            setCategory(cats[i].dataset.category || "");
        });
    }

    input.addEventListener("input", scheduleFilter);
    input.addEventListener("keydown", function (e) {
        if (e.key === "Escape") {
            if (debounceTimer !== null) {
                clearTimeout(debounceTimer);
                debounceTimer = null;
            }
            input.value = "";
            setCategory("");
            input.blur();
        }
    });
})();
