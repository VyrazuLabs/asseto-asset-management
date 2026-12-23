(function () {
    "use strict";

    if (typeof ApexCharts === "undefined") return;

    var HISTORY_REFRESH_MS = 30000;
    var MAX_POINTS = 120;
    var RANGES = ["1D", "1W", "1M", "1Y"];
    var UNIT_BY_TYPE = {
        temperature: "°C",
        humidity: "%",
        sound: "dB",
    };

    function getTheme() {
        var isDark =
            document.body.classList.contains("theme-dark") ||
            document.body.classList.contains("dark") ||
            localStorage.getItem("theme") === "theme-dark";
        return {
            mode: isDark ? "dark" : "light",
            value: isDark ? "#FFFFFF" : "#1E293B",
            track: isDark ? "#2D2D44" : "#F1F5F9",
            grid: isDark ? "rgba(148, 163, 184, 0.15)" : "rgba(148, 163, 184, 0.25)",
            label: isDark ? "#CBD5E1" : "#64748B",
        };
    }

    function formatValue(value) {
        if (!Number.isFinite(value)) return "--";
        return String(Number(value.toFixed(2)));
    }

    function initDeviceTelemetry(root) {
        if (!root || root.dataset.telemetryInitialized === "true") return;
        root.dataset.telemetryInitialized = "true";

        var deviceId = String(root.dataset.deviceId || "");
        var pairingStatusUrl = root.dataset.pairingStatusUrl || "";
        var historyUrl = root.dataset.historyUrl || "";
        var started = false;
        var historyTimer = null;
        var socket = null;

        var bodyEl = root.querySelector("[data-telemetry-body]");
        var pairingNoticeEl = root.querySelector("[data-telemetry-pairing-notice]");
        var gaugesEl = root.querySelector("[data-telemetry-gauges]");
        var chartsEl = root.querySelector("[data-telemetry-charts]");
        var emptyEl = root.querySelector("[data-telemetry-empty]");
        var statusEl = root.querySelector("[data-telemetry-status]");
        var updatedEl = root.querySelector("[data-telemetry-updated]");

        if (!bodyEl || !gaugesEl) return;

        var gauges = new Map();
        var ranges = new Map();
        var readings = new Map();
        var charts = new Map();
        var seriesData = new Map();
        var chartRanges = new Map(); // per-telemetry range
        var telemetryMeta = new Map(); // key -> { name, sensor, unit }
        var unitStoragePrefix = "asseto:telemetry-unit:" + (deviceId || "device") + ":";

        function defaultUnit(key) {
            return UNIT_BY_TYPE[String(key || "").toLowerCase()] || "";
        }

        function getStoredUnit(key) {
            try {
                return localStorage.getItem(unitStoragePrefix + String(key)) || "";
            } catch (error) {
                return "";
            }
        }

        function storeUnit(key, unit) {
            try {
                localStorage.setItem(unitStoragePrefix + String(key), String(unit));
            } catch (error) {
                // Storage is best-effort; live payloads still update the UI.
            }
        }

        function getTelemetryName(key) {
            var meta = telemetryMeta.get(String(key));
            return (meta && meta.name) || String(key);
        }

        function getTelemetryUnit(key) {
            var meta = telemetryMeta.get(String(key));
            return (meta && meta.unit) || getStoredUnit(key) || defaultUnit(key);
        }

        function mergeTelemetryMeta(key, meta) {
            if (!meta) return;
            var k = String(key);
            var current = telemetryMeta.get(k) || { name: k, sensor: "", unit: "" };
            var name = String(meta.name || meta.key || k || "").trim();
            var sensor = String(meta.sensor || "").trim();
            var unit = String(meta.unit || "").trim();
            if (name) current.name = name;
            if (sensor) current.sensor = sensor;
            if (unit) {
                current.unit = unit;
                storeUnit(k, unit);
            }
            if (!current.unit) current.unit = getStoredUnit(k);
            if (!current.name) current.name = k;
            telemetryMeta.set(k, current);

            var reading = readings.get(k);
            if (reading) {
                if (!reading.sensor && current.sensor) reading.sensor = current.sensor;
                if (!reading.unit && current.unit) reading.unit = current.unit;
                readings.set(k, reading);
            }
        }

        function getRange(type, value) {
            var range = ranges.get(type);
            if (!range) {
                range = { min: Math.min(0, value), max: Math.max(100, value) };
                ranges.set(type, range);
            } else {
                range.min = Math.min(range.min, value);
                range.max = Math.max(range.max, value);
                if (range.max === range.min) range.max = range.min + 1;
            }
            return range;
        }

        function toPercent(type, value) {
            var range = getRange(type, value);
            return Math.max(
                0,
                Math.min(100, ((value - range.min) * 100) / (range.max - range.min))
            );
        }

        function gaugeMeta(type, reading) {
            var name = getTelemetryName(type);
            var unit = getTelemetryUnit(type) || (reading && reading.unit) || "";
            return unit ? name + " · " + unit : name;
        }

        function gaugeOptions(type, reading) {
            var config = getTheme();
            var value = reading.value;
            var unit = getTelemetryUnit(type) || reading.unit;
            unit = unit ? " " + unit : "";
            var percent = toPercent(type, value);
            return {
                series: [percent],
                chart: {
                    type: "radialBar",
                    height: 220,
                    background: "transparent",
                    fontFamily: "inherit",
                    toolbar: { show: false },
                    animations: { enabled: true, easing: "easeinout", speed: 400 },
                },
                colors: ["#4F46E5"],
                fill: {
                    type: "gradient",
                    gradient: {
                        shade: "dark",
                        type: "horizontal",
                        shadeIntensity: 1,
                        gradientToColors: ["#0EA5E9"],
                        inverseColors: true,
                        opacityFrom: 1,
                        opacityTo: 1,
                        stops: [0, 100],
                    },
                },
                stroke: { lineCap: "round" },
                plotOptions: {
                    radialBar: {
                        startAngle: -90,
                        endAngle: 90,
                        hollow: { size: "68%" },
                        track: {
                            background: config.track,
                            strokeWidth: "97%",
                            margin: 5,
                            dropShadow: { enabled: false },
                        },
                        dataLabels: {
                            name: { show: false },
                            value: {
                                show: true,
                                fontSize: "22px",
                                fontWeight: 700,
                                color: config.value,
                                offsetY: -4,
                                formatter: function () {
                                    return formatValue(value) + unit;
                                },
                            },
                        },
                    },
                },
                tooltip: { enabled: false },
                theme: { mode: config.mode },
            };
        }

        function createGauge(type, reading) {
            var card = document.createElement("div");
            card.className = "device-telemetry-gauge-card";

            var title = document.createElement("div");
            title.className = "device-telemetry-gauge-title";
            title.textContent = getTelemetryName(type);

            var meta = document.createElement("div");
            meta.className = "device-telemetry-gauge-meta";
            meta.textContent = gaugeMeta(type, reading);

            var container = document.createElement("div");
            container.className = "device-telemetry-gauge";

            card.appendChild(title);
            card.appendChild(meta);
            card.appendChild(container);
            gaugesEl.appendChild(card);

            var chart = new ApexCharts(container, gaugeOptions(type, reading));
            chart.render();
            gauges.set(type, { chart: chart, card: card, title: title, meta: meta });
        }

        function renderGauges(types) {
            types.forEach(function (type) {
                var reading = readings.get(type);
                if (gauges.has(type)) {
                    var gauge = gauges.get(type);
                    gauge.title.textContent = getTelemetryName(type);
                    gauge.meta.textContent = gaugeMeta(type, reading);
                    gauge.chart.updateOptions(gaugeOptions(type, reading), true, false);
                } else {
                    createGauge(type, reading);
                }
            });

            gauges.forEach(function (gauge, type) {
                if (types.indexOf(type) === -1) {
                    gauge.chart.destroy();
                    gauge.card.remove();
                    gauges.delete(type);
                }
            });
        }

        function chartOptions(type, points, unit) {
            var config = getTheme();
            var yLabel = unit || getTelemetryUnit(type);
            yLabel = yLabel ? String(yLabel) : "";
            return {
                series: [{ name: getTelemetryName(type), data: points.slice() }],
                chart: {
                    type: "area",
                    height: 260,
                    background: "transparent",
                    fontFamily: "inherit",
                    toolbar: { show: false },
                    animations: { enabled: true, easing: "easeinout", speed: 350 },
                    zoom: { enabled: false },
                },
                colors: ["#4F46E5"],
                dataLabels: { enabled: false },
                stroke: { curve: "smooth", width: 2 },
                fill: {
                    type: "gradient",
                    gradient: {
                        shadeIntensity: 1,
                        opacityFrom: 0.35,
                        opacityTo: 0.05,
                        stops: [0, 90, 100],
                    },
                },
                markers: { size: 0 },
                xaxis: {
                    type: "datetime",
                    labels: {
                        datetimeUTC: false,
                        style: { colors: config.label, fontSize: "11px" },
                    },
                    axisBorder: { show: false },
                    axisTicks: { show: false },
                },
                yaxis: {
                    labels: {
                        style: { colors: config.label, fontSize: "11px" },
                        formatter: function (val) {
                            if (!Number.isFinite(val)) return "";
                            return Number(val.toFixed(2)) + (yLabel ? " " + yLabel : "");
                        },
                    },
                },
                grid: { borderColor: config.grid, strokeDashArray: 4 },
                tooltip: {
                    theme: config.mode,
                    x: { format: "dd MMM HH:mm:ss" },
                    y: {
                        formatter: function (val) {
                            if (!Number.isFinite(val)) return "--";
                            return Number(val.toFixed(2)) + (yLabel ? " " + yLabel : "");
                        },
                    },
                },
                theme: { mode: config.mode },
            };
        }

        function normalizeRange(range) {
            var r = String(range || "1D").toUpperCase();
            return RANGES.indexOf(r) === -1 ? "1D" : r;
        }

        function getChartRange(type) {
            return normalizeRange(chartRanges.get(type) || "1D");
        }

        function setChartRangeButtons(entry, range) {
            if (!entry || !entry.rangeButtons) return;
            entry.rangeButtons.forEach(function (btn) {
                var value = normalizeRange(btn.getAttribute("data-telemetry-range"));
                var active = value === range;
                btn.classList.toggle("active", active);
                btn.setAttribute("aria-pressed", active ? "true" : "false");
            });
        }

        function buildRangeControls(type) {
            var wrap = document.createElement("div");
            wrap.className = "device-telemetry-range device-telemetry-range--chart";
            wrap.setAttribute("aria-label", "Telemetry range for " + String(type));
            RANGES.forEach(function (r) {
                var btn = document.createElement("button");
                btn.type = "button";
                btn.className = "device-telemetry-range-btn";
                btn.setAttribute("data-telemetry-range", r);
                btn.setAttribute("aria-pressed", "false");
                btn.textContent = r;
                btn.addEventListener("click", function () {
                    var next = normalizeRange(r);
                    if (next === getChartRange(type)) return;
                    loadHistoryForType(type, next);
                });
                wrap.appendChild(btn);
            });
            return wrap;
        }

        function ensureChart(type, reading) {
            if (!chartsEl) return null;
            var points = seriesData.get(type) || [];
            var existing = charts.get(type);
            var name = getTelemetryName(type);
            var unit = getTelemetryUnit(type) || (reading && reading.unit) || "";

            if (existing) {
                existing.title.textContent = name;
                existing.meta.textContent = unit ? name + " · " + unit : name;
                existing.unit = unit;
                existing.chart.updateOptions(chartOptions(type, points, unit), false, false);
                setChartRangeButtons(existing, getChartRange(type));
                return existing;
            }

            var card = document.createElement("div");
            card.className = "device-telemetry-chart-card";

            var head = document.createElement("div");
            head.className = "device-telemetry-chart-head";

            var titleWrap = document.createElement("div");
            titleWrap.className = "device-telemetry-chart-title-wrap";

            var title = document.createElement("div");
            title.className = "device-telemetry-gauge-title";
            title.textContent = name;

            var meta = document.createElement("div");
            meta.className = "device-telemetry-gauge-meta";
            meta.textContent = unit ? name + " · " + unit : name;

            titleWrap.appendChild(title);
            titleWrap.appendChild(meta);

            var rangeWrap = buildRangeControls(type);
            head.appendChild(titleWrap);
            head.appendChild(rangeWrap);

            var container = document.createElement("div");
            container.className = "device-telemetry-chart";

            card.appendChild(head);
            card.appendChild(container);
            chartsEl.appendChild(card);

            var chart = new ApexCharts(container, chartOptions(type, points, unit));
            chart.render();
            var entry = {
                chart: chart,
                card: card,
                title: title,
                meta: meta,
                unit: unit,
                rangeButtons: Array.from(rangeWrap.querySelectorAll("[data-telemetry-range]")),
            };
            charts.set(type, entry);
            chartRanges.set(type, getChartRange(type));
            setChartRangeButtons(entry, getChartRange(type));
            return entry;
        }

        function renderCharts(types) {
            if (!chartsEl) return;
            var seen = new Set(types);

            // Ensure charts exist for any types that have history data too.
            seriesData.forEach(function (_points, type) {
                seen.add(type);
            });

            seen.forEach(function (type) {
                var reading = readings.get(type) || { sensor: type, unit: "" };
                ensureChart(type, reading);
            });

            charts.forEach(function (entry, type) {
                if (!seen.has(type)) {
                    entry.chart.destroy();
                    entry.card.remove();
                    charts.delete(type);
                }
            });
        }

        function updateChartSeries(type) {
            var entry = charts.get(type);
            if (!entry) return;
            var points = seriesData.get(type) || [];
            entry.chart.updateSeries(
                [{ name: getTelemetryName(type), data: points.slice() }],
                true
            );
        }

        function setSeriesFromHistory(seriesList) {
            if (!Array.isArray(seriesList)) return;
            seriesList.forEach(function (item) {
                if (!item || !item.key) return;
                var key = String(item.key);
                mergeTelemetryMeta(key, item);
                var points = Array.isArray(item.points) ? item.points : [];
                var normalized = [];
                points.forEach(function (p) {
                    if (!p) return;
                    var x = Number(p.x);
                    var y = Number(p.y);
                    if (!Number.isFinite(x) || !Number.isFinite(y)) return;
                    normalized.push({ x: x, y: y });
                });
                if (normalized.length > MAX_POINTS) {
                    normalized = normalized.slice(normalized.length - MAX_POINTS);
                }
                seriesData.set(key, normalized);
                // Seed a reading so gauge/chart titles show even before live WS.
                if (!readings.has(key) && normalized.length) {
                    readings.set(key, {
                        value: normalized[normalized.length - 1].y,
                        sensor: getTelemetryName(key),
                        unit: getTelemetryUnit(key),
                    });
                }
                ensureChart(key, readings.get(key));
                updateChartSeries(key);
            });
        }

        function appendLivePoint(type, value, timestampMs) {
            // Only append live points when this telemetry chart is in 1D mode.
            if (getChartRange(type) !== "1D") return;
            var points = seriesData.get(type) || [];
            var x = Number(timestampMs || Date.now());
            var y = Number(value);
            if (!Number.isFinite(x) || !Number.isFinite(y)) return;
            var last = points.length ? points[points.length - 1] : null;
            // Avoid flooding duplicate timestamps.
            if (last && Math.abs(last.x - x) < 500 && last.y === y) return;
            points.push({ x: x, y: y });
            if (points.length > MAX_POINTS) {
                points = points.slice(points.length - MAX_POINTS);
            }
            seriesData.set(type, points);
            updateChartSeries(type);
        }

        function loadHistoryForType(type, range) {
            if (!historyUrl) return Promise.resolve();
            var key = String(type);
            var selected = normalizeRange(range || getChartRange(key));
            chartRanges.set(key, selected);
            var entry = charts.get(key);
            if (entry) setChartRangeButtons(entry, selected);

            var url = historyUrl + (historyUrl.indexOf("?") === -1 ? "?" : "&") +
                "range=" + encodeURIComponent(selected) +
                "&limit=" + MAX_POINTS +
                "&key=" + encodeURIComponent(key);

            return fetch(url, { credentials: "same-origin" })
                .then(function (response) {
                    if (!response.ok) throw new Error("History request failed");
                    return response.json();
                })
                .then(function (data) {
                    var seriesList = (data && data.series) || [];
                    var match = null;
                    for (var i = 0; i < seriesList.length; i++) {
                        if (seriesList[i] && String(seriesList[i].key) === key) {
                            match = seriesList[i];
                            break;
                        }
                    }
                    mergeTelemetryMeta(key, match);
                    var points = (match && Array.isArray(match.points)) ? match.points : [];
                    var normalized = [];
                    points.forEach(function (p) {
                        if (!p) return;
                        var x = Number(p.x);
                        var y = Number(p.y);
                        if (!Number.isFinite(x) || !Number.isFinite(y)) return;
                        normalized.push({ x: x, y: y });
                    });
                    if (normalized.length > MAX_POINTS) {
                        normalized = normalized.slice(normalized.length - MAX_POINTS);
                    }
                    seriesData.set(key, normalized);
                    if (!readings.has(key) && normalized.length) {
                        readings.set(key, {
                            value: normalized[normalized.length - 1].y,
                            sensor: getTelemetryName(key),
                            unit: getTelemetryUnit(key),
                        });
                    }
                    ensureChart(key, readings.get(key) || { sensor: getTelemetryName(key), unit: "" });
                    updateChartSeries(key);
                    render();
                })
                .catch(function () {
                    // History is best-effort; live gauges can still work.
                });
        }

        function loadHistoryAll() {
            if (!historyUrl) return Promise.resolve();
            var url = historyUrl + (historyUrl.indexOf("?") === -1 ? "?" : "&") +
                "range=1D&limit=" + MAX_POINTS;
            return fetch(url, { credentials: "same-origin" })
                .then(function (response) {
                    if (!response.ok) throw new Error("History request failed");
                    return response.json();
                })
                .then(function (data) {
                    var seriesList = (data && data.series) || [];
                    seriesList.forEach(function (item) {
                        if (!item || !item.key) return;
                        var key = String(item.key);
                        mergeTelemetryMeta(key, item);
                        if (!chartRanges.has(key)) chartRanges.set(key, "1D");
                        // Only apply bulk 1D data to charts that are in 1D mode.
                        if (getChartRange(key) !== "1D") return;

                        var points = Array.isArray(item.points) ? item.points : [];
                        var normalized = [];
                        points.forEach(function (p) {
                            if (!p) return;
                            var x = Number(p.x);
                            var y = Number(p.y);
                            if (!Number.isFinite(x) || !Number.isFinite(y)) return;
                            normalized.push({ x: x, y: y });
                        });
                        if (normalized.length > MAX_POINTS) {
                            normalized = normalized.slice(normalized.length - MAX_POINTS);
                        }
                        seriesData.set(key, normalized);
                        if (!readings.has(key) && normalized.length) {
                            readings.set(key, {
                                value: normalized[normalized.length - 1].y,
                                sensor: getTelemetryName(key),
                                unit: getTelemetryUnit(key),
                            });
                        }
                        ensureChart(key, readings.get(key) || { sensor: getTelemetryName(key), unit: "" });
                        updateChartSeries(key);
                    });
                    render();
                })
                .catch(function () {
                    // History is best-effort; live gauges can still work.
                });
        }

        function render() {
            var types = Array.from(readings.keys());
            var hasHistory = seriesData.size > 0;
            if (emptyEl) emptyEl.hidden = types.length > 0 || hasHistory;
            renderGauges(types);
            renderCharts(types);
            if (updatedEl) updatedEl.textContent = new Date().toLocaleTimeString();
        }

        function setStatus(text, live) {
            if (!statusEl) return;
            statusEl.textContent = text;
            statusEl.classList.toggle("live", Boolean(live));
        }

        function applyTheme() {
            var config = getTheme();
            gauges.forEach(function (gauge) {
                gauge.chart.updateOptions(
                    {
                        theme: { mode: config.mode },
                        plotOptions: {
                            radialBar: {
                                track: { background: config.track },
                                dataLabels: { value: { color: config.value } },
                            },
                        },
                    },
                    false,
                    false
                );
            });
            charts.forEach(function (entry, type) {
                var points = seriesData.get(type) || [];
                entry.unit = getTelemetryUnit(type);
                entry.chart.updateOptions(chartOptions(type, points, entry.unit), false, false);
            });
        }

        function connect() {
            var scheme = window.location.protocol === "https:" ? "wss://" : "ws://";
            socket = new WebSocket(
                scheme + window.location.host + "/ws/iot/device/random-data"
            );

            socket.onopen = function () {
                setStatus("Live", true);
            };

            socket.onmessage = function (event) {
                var message;
                try {
                    message = JSON.parse(event.data);
                } catch (error) {
                    return;
                }
                if (!message || message.type !== "sensor_message") return;

                var payload = message.data || {};
                var next = new Map();
                var now = Date.now();

                Object.keys(payload).forEach(function (key) {
                    var detail = payload[key];
                    if (!detail || typeof detail !== "object") return;
                    var sensorId = String(detail.device_id || detail.sensor || "");
                    if (deviceId && sensorId && sensorId !== deviceId) return;

                    var value = parseFloat(detail.value);
                    if (!Number.isFinite(value)) return;
                    var type = String(key);
                    mergeTelemetryMeta(type, {
                        name: type,
                        sensor: detail.sensor,
                        unit: detail.unit,
                    });
                    next.set(type, {
                        value: value,
                        sensor: getTelemetryName(type),
                        unit: getTelemetryUnit(type),
                    });
                    appendLivePoint(type, value, now);
                });
                if (!next.size) return;

                readings.clear();
                next.forEach(function (reading, type) {
                    readings.set(type, reading);
                });
                render();
            };

            socket.onclose = function () {
                setStatus("Disconnected", false);
                setTimeout(connect, 3000);
            };

            socket.onerror = function () {
                try { socket.close(); } catch (e) {}
            };
        }

        var observer = new MutationObserver(function () {
            applyTheme();
        });
        observer.observe(document.body, {
            attributes: true,
            attributeFilter: ["class"],
        });

        function refreshSelectedRanges() {
            if (!historyUrl) return;
            // Refresh 1D charts via the single bulk call.
            loadHistoryAll();
            // Refresh non-1D charts individually (per-chart analysis windows).
            chartRanges.forEach(function (range, key) {
                var r = normalizeRange(range);
                if (r !== "1D") {
                    loadHistoryForType(key, r);
                }
            });
        }

        function start() {
            if (started) return;
            started = true;
            bodyEl.hidden = false;
            if (pairingNoticeEl) pairingNoticeEl.hidden = true;
            setStatus("Connecting…", false);
            loadHistoryAll().then(function () {
                connect();
            });
            if (historyUrl) {
                historyTimer = setInterval(refreshSelectedRanges, HISTORY_REFRESH_MS);
            }
        }

        function watchPairing() {
            if (!pairingStatusUrl) return;
            fetch(pairingStatusUrl, { credentials: "same-origin" })
                .then(function (response) {
                    if (!response.ok) throw new Error("Request failed");
                    return response.text();
                })
                .then(function (html) {
                    var documentFragment = new DOMParser().parseFromString(html, "text/html");
                    var status = documentFragment.querySelector("[data-is-paired]");
                    if (status && Number(status.dataset.isPaired) === 2) {
                        start();
                        return;
                    }
                    setTimeout(watchPairing, 2000);
                })
                .catch(function () {
                    setTimeout(watchPairing, 2000);
                });
        }

        if (Number(root.dataset.isPaired) === 2) {
            start();
        } else {
            watchPairing();
        }

        window.addEventListener("beforeunload", function () {
            if (historyTimer) clearInterval(historyTimer);
            if (socket) {
                try { socket.close(); } catch (e) {}
            }
        });
    }

    function initAll() {
        document.querySelectorAll("[data-device-telemetry]").forEach(initDeviceTelemetry);
    }

    document.addEventListener("DOMContentLoaded", initAll);
    window.initDeviceTelemetry = initDeviceTelemetry;
})();
