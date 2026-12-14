(function () {
    "use strict";

    if (typeof ApexCharts === "undefined") return;

    function getTheme() {
        const isDark =
            document.body.classList.contains("theme-dark") ||
            document.body.classList.contains("dark") ||
            localStorage.getItem("theme") === "theme-dark";
        return {
            mode: isDark ? "dark" : "light",
            value: isDark ? "#FFFFFF" : "#1E293B",
            track: isDark ? "#2D2D44" : "#F1F5F9",
        };
    }

    function formatValue(value) {
        if (!Number.isFinite(value)) return "--";
        return String(Number(value.toFixed(2)));
    }

    function initDeviceTelemetry(root) {
        if (!root || root.dataset.telemetryInitialized === "true") return;
        root.dataset.telemetryInitialized = "true";

        const deviceId = String(root.dataset.deviceId || "");
        const pairingStatusUrl = root.dataset.pairingStatusUrl || "";
        let started = false;

        const bodyEl = root.querySelector("[data-telemetry-body]");
        const pairingNoticeEl = root.querySelector("[data-telemetry-pairing-notice]");
        const gaugesEl = root.querySelector("[data-telemetry-gauges]");
        const emptyEl = root.querySelector("[data-telemetry-empty]");
        const statusEl = root.querySelector("[data-telemetry-status]");
        const updatedEl = root.querySelector("[data-telemetry-updated]");

        if (!bodyEl || !gaugesEl) return;

        const gauges = new Map();
        const ranges = new Map();
        const readings = new Map();

        function getRange(type, value) {
            let range = ranges.get(type);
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
            const range = getRange(type, value);
            return Math.max(
                0,
                Math.min(100, ((value - range.min) * 100) / (range.max - range.min))
            );
        }

        function gaugeMeta(type, reading) {
            const parts = [];
            if (!reading.sensor) parts.push(String(type));
            if (reading.unit) parts.push(String(reading.unit));
            return parts.join(" · ");
        }

        function gaugeOptions(type, reading) {
            const config = getTheme();
            const value = reading.value;
            const unit = reading.unit ? " " + reading.unit : "";
            const percent = toPercent(type, value);
            return {
                series: [percent],
                chart: {
                    type: "radialBar",
                    height: 220,
                    background: "transparent",
                    fontFamily: "inherit",
                    toolbar: { show: false },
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
            const card = document.createElement("div");
            card.className = "device-telemetry-gauge-card";

            const title = document.createElement("div");
            title.className = "device-telemetry-gauge-title";
            title.textContent = reading.sensor || String(type);

            const meta = document.createElement("div");
            meta.className = "device-telemetry-gauge-meta";
            meta.textContent = gaugeMeta(type, reading);

            const container = document.createElement("div");
            container.className = "device-telemetry-gauge";

            card.appendChild(title);
            card.appendChild(meta);
            card.appendChild(container);
            gaugesEl.appendChild(card);

            const chart = new ApexCharts(container, gaugeOptions(type, reading));
            chart.render();
            gauges.set(type, { chart: chart, card: card, title: title, meta: meta });
        }

        function renderGauges(types) {
            types.forEach(function (type) {
                const reading = readings.get(type);
                if (gauges.has(type)) {
                    const gauge = gauges.get(type);
                    gauge.title.textContent = reading.sensor || String(type);
                    gauge.meta.textContent = gaugeMeta(type, reading);
                    gauge.chart.updateOptions(
                        gaugeOptions(type, reading),
                        true,
                        false
                    );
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

        function render() {
            const types = Array.from(readings.keys());
            emptyEl.hidden = types.length > 0;
            renderGauges(types);
            updatedEl.textContent = new Date().toLocaleTimeString();
        }

        function setStatus(text, live) {
            statusEl.textContent = text;
            statusEl.classList.toggle("live", Boolean(live));
        }

        function applyTheme() {
            const config = getTheme();
            gauges.forEach(function (gauge) {
                gauge.chart.updateOptions(
                    {
                        theme: { mode: config.mode },
                        plotOptions: {
                            radialBar: {
                                track: { background: config.track },
                                dataLabels: {
                                    value: { color: config.value },
                                },
                            },
                        },
                    },
                    true,
                    false
                );
            });
        }

        function connect() {
            const scheme = window.location.protocol === "https:" ? "wss://" : "ws://";
            const socket = new WebSocket(
                scheme + window.location.host + "/ws/iot/device/random-data"
            );

            socket.onopen = function () {
                setStatus("Live", true);
            };

            socket.onmessage = function (event) {
                let message;
                try {
                    message = JSON.parse(event.data);
                } catch (error) {
                    return;
                }
                if (!message || message.type !== "sensor_message") return;

                const payload = message.data || {};
                const next = new Map();

                Object.keys(payload).forEach(function (key) {
                    const detail = payload[key];
                    if (!detail || typeof detail !== "object") return;
                    const sensorId = String(detail.device_id || detail.sensor || "");
                    if (deviceId && sensorId && sensorId !== deviceId) return;

                    const value = parseFloat(detail.value);
                    if (!Number.isFinite(value)) return;
                    next.set(String(key), {
                        value: value,
                        sensor: detail.sensor,
                        unit: detail.unit,
                    });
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
                socket.close();
            };
        }

        const observer = new MutationObserver(function () {
            applyTheme();
        });
        observer.observe(document.body, {
            attributes: true,
            attributeFilter: ["class"],
        });

        function start() {
            if (started) return;
            started = true;
            bodyEl.hidden = false;
            if (pairingNoticeEl) pairingNoticeEl.hidden = true;
            setStatus("Connecting…", false);
            connect();
        }

        function watchPairing() {
            if (!pairingStatusUrl) return;
            fetch(pairingStatusUrl, { credentials: "same-origin" })
                .then(function (response) {
                    if (!response.ok) throw new Error("Request failed");
                    return response.text();
                })
                .then(function (html) {
                    const documentFragment = new DOMParser().parseFromString(
                        html,
                        "text/html"
                    );
                    const status = documentFragment.querySelector("[data-is-paired]");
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
    }

    function initAll() {
        document.querySelectorAll("[data-device-telemetry]").forEach(initDeviceTelemetry);
    }

    document.addEventListener("DOMContentLoaded", initAll);
    window.initDeviceTelemetry = initDeviceTelemetry;
})();
