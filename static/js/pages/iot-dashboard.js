/**
 * IoT Dashboard Builder — Premium UI
 * 3-pane layout: Left widget library | Center canvas | Right settings panel
 *
 * Flow:
 *  1. Click/drag widget type from left panel → adds temp widget to canvas (not yet saved)
 *  2. Click widget on canvas → opens right settings panel
 *  3. Configure sensor, title, color, refresh, size → Apply Changes (updates widget in-memory)
 *  4. Save Layout → bulk saves ALL widgets to the DB
 */

// ─── Globals ──────────────────────────────────────────────────────────────────
let grid;
let selectedWidgetEl = null;   // currently selected .grid-stack-item element
let tempWidgetCounter = 0;     // for temp IDs before save
const chartInstances = {};     // widgetId → Chart.js instance

const CSRF     = () => document.getElementById('csrf-token').value;
const DASH_ID  = () => document.getElementById('dashboard-id').value;

// Widget type definitions
const WIDGET_DEFS = {
    line_chart:  { label: 'Line Chart',    icon: 'bi-graph-up',        defaultW: 6, defaultH: 4 },
    bar_chart:   { label: 'Bar Chart',     icon: 'bi-bar-chart-fill',  defaultW: 6, defaultH: 4 },
    gauge:       { label: 'Gauge',         icon: 'bi-speedometer2',    defaultW: 4, defaultH: 4 },
    kpi_card:    { label: 'KPI Card',      icon: 'bi-heart-pulse-fill',defaultW: 4, defaultH: 3 },
    table:       { label: 'Sensor Table',  icon: 'bi-table',           defaultW: 6, defaultH: 5 },
    alert_list:  { label: 'Alert List',    icon: 'bi-bell-fill',       defaultW: 4, defaultH: 4 },
};

// ─── DOM Ready ────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', function () {

    // 1. Init GridStack — 12-column grid
    grid = GridStack.init({
        column: 12,
        cellHeight: 80,
        margin: 10,
        animate: true,
        float: true,
        disableResize: false,
        disableDrag: false,
        resizable: { handles: 'se,sw,ne,nw,e,w,n,s' },
    });

    // 2. Render existing widgets
    document.querySelectorAll('.grid-stack-item').forEach(el => renderWidgetChart(el));

    // 3. Wire left panel tile clicks
    document.querySelectorAll('.db-widget-tile').forEach(tile => {
        tile.addEventListener('click', () => addWidgetToCanvas(tile.dataset.type));
    });

    // 4. New Widget button also picks first type
    document.getElementById('new-widget-btn')?.addEventListener('click', () => {
        addWidgetToCanvas('line_chart');
    });

    // 5. Save Layout
    document.getElementById('save-layout-btn').addEventListener('click', saveLayout);

    // 6. Settings panel close
    document.getElementById('settings-close-btn').addEventListener('click', closeSettingsPanel);

    // 7. Dashboard rename on blur
    const nameInput = document.getElementById('dashboard-name-input');
    if (nameInput) {
        nameInput.addEventListener('blur', renameDashboard);
        nameInput.addEventListener('focus', function () { this.select(); });
    }

    // 8. Widget search filter
    document.getElementById('widget-search-input')?.addEventListener('input', function () {
        const q = this.value.toLowerCase();
        document.querySelectorAll('.db-widget-tile').forEach(tile => {
            const label = tile.querySelector('.db-widget-tile-label').textContent.toLowerCase();
            tile.style.display = label.includes(q) ? '' : 'none';
        });
    });

    // 9. Asset dropdown: initial load
    loadAssets();

    // 10. Cascade: Asset → Device
    document.getElementById('cfg-asset').addEventListener('change', function () {
        const assetId = this.value;
        resetSelect('cfg-device', 'Select Device…');
        resetSelect('cfg-sensor', 'Select Sensor…');
        if (assetId) loadDevices(assetId);
    });

    // 11. Cascade: Device → Sensor
    document.getElementById('cfg-device').addEventListener('change', function () {
        const deviceId = this.value;
        resetSelect('cfg-sensor', 'Select Sensor…');
        if (deviceId) loadSensors(deviceId);
    });

    // 12. Refresh slider display
    const slider = document.getElementById('cfg-refresh');
    slider.addEventListener('input', function () {
        updateSliderDisplay(this.value);
    });

    // 13. Color swatches
    document.querySelectorAll('.db-color-swatch').forEach(sw => {
        sw.addEventListener('click', function () {
            document.querySelectorAll('.db-color-swatch').forEach(s => s.classList.remove('active'));
            this.classList.add('active');
            // Live preview on selected widget
            if (selectedWidgetEl) {
                const color = this.dataset.color;
                selectedWidgetEl.querySelector('.widget-card').style.borderTopColor = color;
                selectedWidgetEl.dataset.color = color;
                rerenderChart(selectedWidgetEl);
            }
        });
    });

    // 14. Width size buttons
    document.querySelectorAll('.db-size-btn').forEach(btn => {
        btn.addEventListener('click', function () {
            document.querySelectorAll('.db-size-btn').forEach(b => b.classList.remove('active'));
            this.classList.add('active');
        });
    });

    // 15. Apply Changes button
    document.getElementById('apply-settings-btn').addEventListener('click', applySettings);

    // 16. Preview button toggle (from builder topbar)
    document.getElementById('preview-btn')?.addEventListener('click', function () {
        const shell = document.querySelector('.dashboard-builder-shell');
        // Switch to Preview Mode
        shell.classList.add('preview-mode');
        grid.disable();
        closeSettingsPanel();
        this.innerHTML = '<i class="bi bi-pencil"></i> Edit Layout';
        this.dataset.preview = 'true';
    });

    // 17. Edit Layout button toggle (from standard page heading)
    document.getElementById('enter-edit-mode-btn')?.addEventListener('click', function () {
        const shell = document.querySelector('.dashboard-builder-shell');
        // Switch to Edit Mode
        shell.classList.remove('preview-mode');
        grid.enable();
        const prevBtn = document.getElementById('preview-btn');
        if (prevBtn) {
            prevBtn.innerHTML = '<i class="bi bi-eye"></i> Preview';
            prevBtn.dataset.preview = 'false';
        }
    });

    // 18. Initial mode setup
    if (document.querySelector('.dashboard-builder-shell').classList.contains('preview-mode')) {
        grid.disable();
    }
});

// ─── Add widget to canvas ─────────────────────────────────────────────────────
function addWidgetToCanvas(type) {
    const def  = WIDGET_DEFS[type] || { label: type, defaultW: 4, defaultH: 4 };
    const tmpId = `tmp_${++tempWidgetCounter}`;
    const color = '#6366f1';
    const title = def.label;

    const html = buildWidgetHTML(tmpId, type, title, color);

    const el = grid.addWidget(html, {
        w: def.defaultW,
        h: def.defaultH,
        autoPosition: true,
    });

    // Tag it as unsaved (no server ID yet)
    el.dataset.widgetId = tmpId;
    el.dataset.type     = type;
    el.dataset.color    = color;
    el.dataset.title    = title;
    el.dataset.sensor   = '';
    el.dataset.refresh  = '30';
    el.dataset.unsaved  = 'true';

    renderWidgetChart(el);
    hideEmptyState();
    selectWidget(el);
}

// ─── Build widget HTML string (for grid.addWidget) ────────────────────────────
function buildWidgetHTML(id, type, title, color) {
    return `
    <div class="grid-stack-item"
         data-widget-id="${id}"
         data-type="${type}"
         data-color="${color}"
         data-title="${title}"
         data-sensor=""
         data-refresh="30"
         data-unsaved="true">
        <div class="grid-stack-item-content widget-card" style="border-top:3px solid ${color}">
            <div class="widget-card-header">
                <span class="widget-drag-handle">⠿</span>
                <span class="widget-title">${escHtml(title)}</span>
                <div class="widget-header-actions">
                    <button class="widget-action-btn settings-btn"
                            onclick="selectWidget(this.closest('.grid-stack-item'))"
                            title="Settings">
                        <i class="bi bi-gear"></i>
                    </button>
                    <button class="widget-action-btn delete-btn"
                            onclick="deleteWidget('${id}')"
                            title="Delete">
                        <i class="bi bi-trash3"></i>
                    </button>
                </div>
            </div>
            <div class="widget-body">
                <div class="widget-chart-container">
                    <canvas class="widget-canvas"></canvas>
                </div>
            </div>
        </div>
    </div>`;
}

// ─── Select widget & open settings panel ──────────────────────────────────────
function selectWidget(el) {
    // Deselect previous
    if (selectedWidgetEl) {
        selectedWidgetEl.classList.remove('selected');
    }
    selectedWidgetEl = el;
    el.classList.add('selected');

    // Populate settings panel
    const id      = el.dataset.widgetId;
    const title   = el.dataset.title   || el.querySelector('.widget-title')?.textContent || '';
    const color   = el.dataset.color   || '#6366f1';
    const refresh = el.dataset.refresh || '30';
    const sensor  = el.dataset.sensor  || '';

    document.getElementById('editing-widget-id').value = id;
    document.getElementById('cfg-title').value         = title;

    updateSliderDisplay(refresh);
    document.getElementById('cfg-refresh').value = refresh;

    // Color swatches
    document.querySelectorAll('.db-color-swatch').forEach(sw => {
        sw.classList.toggle('active', sw.dataset.color === color);
    });

    // Width size buttons — infer from current grid width
    const node = grid.engine.nodes.find(n => n.el === el);
    if (node) {
        document.querySelectorAll('.db-size-btn').forEach(btn => {
            btn.classList.toggle('active', parseInt(btn.dataset.cols) === node.w);
        });
    }

    // Pre-select sensor in dropdowns if already set
    const cfgAsset  = document.getElementById('cfg-asset');
    const cfgDevice = document.getElementById('cfg-device');
    const cfgSensor = document.getElementById('cfg-sensor');

    // Reset cascades (they will be re-populated on open)
    // Sensor may already be set on existing widgets
    if (sensor && cfgSensor.value !== sensor) {
        // Try to find sensor option
        const opt = cfgSensor.querySelector(`option[value="${sensor}"]`);
        if (!opt) {
            // We can't pre-select without knowing asset/device chain easily
            // Just reset; user can re-select if needed
            cfgSensor.value = '';
        } else {
            cfgSensor.value = sensor;
        }
    }

    openSettingsPanel();
}

// ─── Open / Close right panel ─────────────────────────────────────────────────
function openSettingsPanel() {
    document.getElementById('db-right-panel').classList.add('open');
    document.getElementById('no-selection-msg').style.display  = 'none';
    document.getElementById('settings-form-body').style.display = 'flex';
    document.getElementById('settings-form-body').style.flexDirection = 'column';
}

function closeSettingsPanel() {
    document.getElementById('db-right-panel').classList.remove('open');
    if (selectedWidgetEl) selectedWidgetEl.classList.remove('selected');
    selectedWidgetEl = null;
}

// ─── Apply settings to the selected widget ────────────────────────────────────
function applySettings() {
    if (!selectedWidgetEl) return;

    const title   = document.getElementById('cfg-title').value.trim() || 'Widget';
    const color   = document.querySelector('.db-color-swatch.active')?.dataset.color || '#6366f1';
    const refresh = document.getElementById('cfg-refresh').value;
    const sensorId = document.getElementById('cfg-sensor').value;
    const colsBtn  = document.querySelector('.db-size-btn.active');
    const cols     = colsBtn ? parseInt(colsBtn.dataset.cols) : null;

    // Update dataset
    selectedWidgetEl.dataset.title   = title;
    selectedWidgetEl.dataset.color   = color;
    selectedWidgetEl.dataset.refresh = refresh;
    if (sensorId) selectedWidgetEl.dataset.sensor = sensorId;

    // Update visible title
    const titleEl = selectedWidgetEl.querySelector('.widget-title');
    if (titleEl) titleEl.textContent = title;

    // Update border color
    const card = selectedWidgetEl.querySelector('.widget-card');
    if (card) card.style.borderTopColor = color;

    // Resize in grid if cols changed
    if (cols) {
        grid.update(selectedWidgetEl, { w: cols });
    }

    // Re-render chart with new color
    rerenderChart(selectedWidgetEl);

    showToast('Widget updated — remember to Save Layout!', '#6366f1');
}

// ─── Delete widget ─────────────────────────────────────────────────────────────
function deleteWidget(id) {
    if (!confirm('Remove this widget from the dashboard?')) return;

    const el = document.querySelector(`.grid-stack-item[data-widget-id="${id}"]`);
    if (!el) return;

    if (el === selectedWidgetEl) closeSettingsPanel();

    // Destroy chart
    if (chartInstances[id]) {
        chartInstances[id].destroy();
        delete chartInstances[id];
    }

    grid.removeWidget(el);

    // If it was a saved widget (not tmp_*), mark for deletion
    if (!id.startsWith('tmp_')) {
        fetch(`/iot/dashboards/widget/${id}/delete/`, {
            method: 'POST',
            headers: { 'X-CSRFToken': CSRF() }
        });
    }

    // Show empty state if no widgets left
    if (grid.engine.nodes.length === 0) {
        document.getElementById('empty-state-msg').style.display = '';
    }
}

// ─── Save Layout — bulk upsert all widgets ────────────────────────────────────
function saveLayout() {
    const nodes = grid.engine.nodes;
    if (nodes.length === 0) {
        showToast('No widgets to save.', '#f59e0b');
        return;
    }

    // Collect all widget data
    const payload = nodes.map(n => {
        const el = n.el;
        return {
            id:              el.dataset.widgetId,      // tmp_x or real UUID
            widget_type:     el.dataset.type,
            title:           el.dataset.title   || el.querySelector('.widget-title')?.textContent || 'Widget',
            sensor:          el.dataset.sensor  || null,
            color:           el.dataset.color   || '#6366f1',
            refresh_interval: el.dataset.refresh || '30',
            x: n.x,
            y: n.y,
            w: n.w,
            h: n.h,
        };
    });

    const btn = document.getElementById('save-layout-btn');
    btn.disabled = true;
    btn.innerHTML = '<i class="bi bi-hourglass-split"></i> Saving…';

    fetch(`/iot/dashboards/${DASH_ID()}/save-layout/`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': CSRF()
        },
        body: JSON.stringify(payload)
    })
    .then(res => res.json())
    .then(data => {
        if (data.status === 'success') {
            // Update temp IDs → real UUIDs returned from server
            if (data.id_map) {
                Object.entries(data.id_map).forEach(([tmpId, realId]) => {
                    const el = document.querySelector(`.grid-stack-item[data-widget-id="${tmpId}"]`);
                    if (el) {
                        el.dataset.widgetId = realId;
                        el.dataset.unsaved  = 'false';
                        // Update delete button onclick
                        const delBtn = el.querySelector('.delete-btn');
                        if (delBtn) delBtn.setAttribute('onclick', `deleteWidget('${realId}')`);
                        const setBtn = el.querySelector('.settings-btn');
                        if (setBtn) setBtn.setAttribute('onclick', `selectWidget(this.closest('.grid-stack-item'))`);
                        // Re-map chart instance
                        if (chartInstances[tmpId]) {
                            chartInstances[realId] = chartInstances[tmpId];
                            delete chartInstances[tmpId];
                        }
                    }
                });
            }
            showToast('Layout saved successfully!', '#10b981');
            // Reload sidebar list
            document.body.dispatchEvent(new Event('dashboardListChanged'));
        } else {
            showToast('Error saving layout: ' + (data.error || 'Unknown error'), '#ef4444');
        }
    })
    .catch(err => {
        showToast('Network error: ' + err.message, '#ef4444');
    })
    .finally(() => {
        btn.disabled = false;
        btn.innerHTML = '<i class="bi bi-check-lg"></i> Save Layout';
    });
}

// ─── Rename Dashboard ────────────────────────────────────────────────────────
function renameDashboard() {
    const input = document.getElementById('dashboard-name-input');
    const name  = input.value.trim();
    const url   = document.getElementById('rename-url').value;
    if (!name || !url) return;

    fetch(url, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-CSRFToken': CSRF()
        },
        body: `name=${encodeURIComponent(name)}`
    }).then(res => res.text()).then(newName => {
        if (newName) document.title = `IoT Dashboard Builder — ${newName}`;
    });
}

// ─── Asset / Device / Sensor cascade ─────────────────────────────────────────
function loadAssets() {
    fetch('/iot/dashboards/ajax/assets/')
        .then(r => r.json())
        .then(data => {
            const sel = document.getElementById('cfg-asset');
            data.assets.forEach(a => sel.options.add(new Option(a.name, a.id)));
        });
}

function loadDevices(assetId) {
    fetch(`/iot/dashboards/ajax/devices/${assetId}/`)
        .then(r => r.json())
        .then(data => {
            const sel = document.getElementById('cfg-device');
            data.devices.forEach(d => sel.options.add(new Option(d.name, d.id)));
            sel.disabled = false;
        });
}

function loadSensors(deviceId) {
    fetch(`/iot/dashboards/ajax/sensors/${deviceId}/`)
        .then(r => r.json())
        .then(data => {
            const sel = document.getElementById('cfg-sensor');
            const currentWidgetType = selectedWidgetEl ? selectedWidgetEl.dataset.type : null;
            
            data.sensors.forEach(s => {
                const compat = s.compatibility || { allowed: [] };
                const isAllowed = !currentWidgetType || compat.allowed.includes(currentWidgetType);
                
                let label = `${s.name} (${s.sensor_type})`;
                if (!isAllowed) {
                    label += ' — Incompatible ❌';
                } else if (compat.best === currentWidgetType) {
                    label += ' — Best Match ⭐';
                }

                const opt = new Option(label, s.id);
                opt.dataset.compat = JSON.stringify(compat);
                
                if (!isAllowed) {
                    opt.disabled = true;
                }
                
                sel.options.add(opt);
            });
            sel.disabled = false;
        });
}

function resetSelect(id, placeholder) {
    const sel = document.getElementById(id);
    sel.innerHTML = `<option value="">${placeholder}</option>`;
    sel.disabled = true;
}

// ─── Render chart for a widget element ───────────────────────────────────────
function renderWidgetChart(el) {
    const id    = el.dataset.widgetId;
    const type  = el.dataset.type;
    const color = el.dataset.color || '#6366f1';

    const container = el.querySelector('.widget-chart-container');
    if (!container) return;

    // Destroy old chart
    if (chartInstances[id]) {
        chartInstances[id].destroy();
        delete chartInstances[id];
    }

    if (type === 'kpi_card') {
        container.innerHTML = `
            <div style="text-align:center">
                <div class="kpi-value" style="color:${color}">—</div>
                <div class="kpi-unit">No data</div>
            </div>`;
        return;
    }

    if (type === 'table') {
        container.innerHTML = `
            <table style="width:100%;font-size:0.78rem;border-collapse:collapse">
                <thead><tr style="border-bottom:1px solid #e2e8f0">
                    <th style="padding:4px 8px;text-align:left;color:#94a3b8">Time</th>
                    <th style="padding:4px 8px;text-align:right;color:#94a3b8">Value</th>
                </tr></thead>
                <tbody>
                    <tr><td style="padding:4px 8px">—</td><td style="padding:4px 8px;text-align:right">—</td></tr>
                </tbody>
            </table>`;
        return;
    }

    if (type === 'alert_list') {
        container.innerHTML = `
            <div style="width:100%;font-size:0.78rem;color:#94a3b8;text-align:center;padding:0.5rem">
                <i class="bi bi-bell" style="font-size:1.5rem;display:block;margin-bottom:0.3rem"></i>
                No alerts
            </div>`;
        return;
    }

    // Chart.js for line_chart, bar_chart, gauge
    const canvas = document.createElement('canvas');
    canvas.className = 'widget-canvas';
    container.innerHTML = '';
    container.appendChild(canvas);

    const isGauge = type === 'gauge';
    const chartType = type === 'line_chart' ? 'line' : (type === 'bar_chart' ? 'bar' : 'doughnut');

    const sampleData = isGauge
        ? [65, 35]
        : [14, 28, 19, 37, 22, 45, 31];

    const sampleLabels = isGauge
        ? ['Value', 'Remaining']
        : ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

    const cfg = {
        type: chartType,
        data: {
            labels: sampleLabels,
            datasets: [{
                label: el.dataset.title || 'Sensor',
                data: sampleData,
                backgroundColor: isGauge
                    ? [color, '#e2e8f0']
                    : (chartType === 'bar' ? color + 'cc' : 'transparent'),
                borderColor: color,
                borderWidth: isGauge ? 0 : 2,
                fill: false,
                tension: 0.4,
                pointRadius: 3,
                pointBackgroundColor: color,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 400 },
            plugins: {
                legend: { display: false },
            },
            scales: isGauge ? {} : {
                x: { grid: { color: '#f1f5f9' }, ticks: { font: { size: 10 }, color: '#94a3b8' } },
                y: { grid: { color: '#f1f5f9' }, ticks: { font: { size: 10 }, color: '#94a3b8' } },
            }
        }
    };

    if (isGauge) {
        cfg.options.rotation      = -90;
        cfg.options.circumference = 180;
        cfg.options.cutout        = '75%';
        delete cfg.options.scales;
    }

    chartInstances[id] = new Chart(canvas, cfg);
}

function rerenderChart(el) {
    renderWidgetChart(el);
}

// ─── Helpers ──────────────────────────────────────────────────────────────────
function hideEmptyState() {
    const el = document.getElementById('empty-state-msg');
    if (el) el.style.display = 'none';
}

function updateSliderDisplay(val) {
    const display = document.getElementById('slider-val-display');
    if (display) display.textContent = `${val}s`;
    // Update the fill track via CSS variable
    const slider = document.getElementById('cfg-refresh');
    if (slider) {
        const pct = ((val - slider.min) / (slider.max - slider.min)) * 100;
        slider.style.setProperty('--pct', pct + '%');
    }
}

function showToast(msg, color) {
    if (typeof Toastify !== 'undefined') {
        Toastify({ text: msg, duration: 3000, backgroundColor: color, gravity: 'bottom', position: 'right' }).showToast();
    } else {
        console.log(msg);
    }
}

function escHtml(str) {
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}
