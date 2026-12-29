// main.js — Spendly client-side enhancements

// Count-up for dashboard stat tiles: animates [data-countup] elements from 0
// to their target on load. The server-rendered text inside the element is the
// no-JS fallback; the animation starts over it only when motion is allowed.
(function () {
    "use strict";

    // Group with en-US (western commas) to match the server-rendered
    // "{:,.2f}" format byte-for-byte; en-IN would diverge above 100,000.
    function format(value, decimals, prefix) {
        var formatted = value.toLocaleString("en-US", {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        });
        return prefix + formatted;
    }

    function countUp(el) {
        var target = parseFloat(el.getAttribute("data-countup"));
        if (!isFinite(target) || target <= 0) return;
        var decimals = parseInt(el.getAttribute("data-decimals"), 10);
        if (!isFinite(decimals)) decimals = 2;
        var prefix = el.getAttribute("data-prefix") || "";
        var duration = 700;
        var start = null;

        function step(ts) {
            if (start === null) start = ts;
            var t = Math.min((ts - start) / duration, 1);
            // ease-out cubic
            var eased = 1 - Math.pow(1 - t, 3);
            el.textContent = format(target * eased, decimals, prefix);
            if (t < 1) requestAnimationFrame(step);
        }

        el.textContent = format(0, decimals, prefix);
        requestAnimationFrame(step);
    }

    document.addEventListener("DOMContentLoaded", function () {
        var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        document.querySelectorAll("[data-countup]").forEach(function (el) {
            if (!reduced) countUp(el);
            // reduced motion (or no-JS): keep the server-rendered value
        });
    });
})();
