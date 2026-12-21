/**
 * IoT Dashboard Builder — Premium UI
 * 3-pane layout: Left widget library | Center canvas | Right settings panel
 *
 * Flow:
 *  1. Click/drag widget type from left panel → adds temp widget to canvas (not yet saved)
 *  2. Click widget on canvas → opens right settings panel
 *  3. Configure telemetry key, title, color, refresh, size → Apply Changes (updates widget in-memory)
 *  4. Save Layout → bulk saves ALL widgets to the DB
 */

// ─── Globals ──────────────────────────────────────────────────────────────────
let grid;
let selectedWidgetEl = null;   // currently selected .grid-stack-item element
let tempWidgetCounter = 0;     // for temp IDs before save
const chartInstances = {};     // widgetId → Chart.js instance

const CSRF     = () => document.getElementById('csrf-token').value;
const DASH_ID  = () => document.getElementById('dashboard-id').value;

// ─── Unsaved-changes indicator ───────────────────────────────────────────────
let trackDirty = false;   // enabled after initial load so setup events don't count
let isDirty    = false;

function setUnsavedChanges(state) {
    isDirty = state;
    document.getElementById('unsaved-badge')?.classList.toggle('show', state);
}

function markUnsaved() {
    if (trackDirty && !isDirty) setUnsavedChanges(true);
}

// Warn before reload/tab-close while there are unsaved layout changes
window.addEventListener('beforeunload', (e) => {
    if (isDirty) {
        e.preventDefault();
        e.returnValue = '';
    }
});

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

    // 2. Render existing widgets (a chart failure must not break the rest of init)
    document.querySelectorAll('.grid-stack-item').forEach(el => {
        try { renderWidgetChart(el); } catch (err) { console.error('Widget render failed:', err); }
    });

    // 2b. Re-fit ApexCharts when a widget is resized on the grid
    grid.on('resizestop', (event, el) => {
        const chart = el && chartInstances[el.dataset.widgetId];
        if (chart && typeof chart.windowResize === 'function') chart.windowResize();
    });

    // 2c. Widget added / moved / resized / removed on the grid → unsaved
    grid.on('change', () => markUnsaved());

    // 2d. Start tracking unsaved changes (no grid mutations happen during setup)
    trackDirty = true;

    // 3. Wire left panel tile clicks
    document.querySelectorAll('.db-widget-tile').forEach(tile => {
        tile.addEventListener('click', () => addWidgetToCanvas(tile.dataset.type));
    });

    // 4. "+ Add Widget" button & empty state → open widget catalog drawer
    document.getElementById('add-widget-btn')?.addEventListener('click', () => {
        openDrawer('catalog');
    });
    document.getElementById('empty-state-msg')?.addEventListener('click', () => {
        openDrawer('catalog');
    });

    // 5. Save Layout
    document.getElementById('save-layout-btn').addEventListener('click', saveLayout);

    // 6. Drawer close & back buttons
    document.getElementById('catalog-close-btn')?.addEventListener('click', closeDrawer);
    document.getElementById('settings-close-btn')?.addEventListener('click', closeDrawer);
    document.getElementById('settings-back-btn')?.addEventListener('click', () => {
        setDrawerMode('catalog');
    });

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
        resetSelect('cfg-telemetry-key', 'Select Telemetry Key…');
        if (assetId) loadDevices(assetId);
    });

    // 11. Cascade: Device → Telemetry Key
    document.getElementById('cfg-device').addEventListener('change', function () {
        const deviceId = this.value;
        resetSelect('cfg-telemetry-key', 'Select Telemetry Key…');
        if (deviceId) loadTelemetryKeys(deviceId);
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
                const changed = selectedWidgetEl.dataset.color !== color;
                selectedWidgetEl.querySelector('.widget-card').style.borderTopColor = color;
                selectedWidgetEl.dataset.color = color;
                rerenderChart(selectedWidgetEl);
                if (changed) markUnsaved();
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
    el.dataset.telemetryKey = '';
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
         data-telemetry-key=""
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
    const telemetryKey = el.dataset.telemetryKey || '';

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

    // Widget-type-specific options: show only the groups valid for this type
    applyTypeSpecificVisibility(el.dataset.type || '');
    populateTypeSpecificFields(el);

    // Pre-select telemetry key in dropdowns if already set
    const cfgAsset  = document.getElementById('cfg-asset');
    const cfgDevice = document.getElementById('cfg-device');
    const cfgTelemetryKey = document.getElementById('cfg-telemetry-key');

    // Reset cascades (they will be re-populated on open)
    // Telemetry key may already be set on existing widgets
    if (telemetryKey && cfgTelemetryKey.value !== telemetryKey) {
        // Try to find telemetry key option
        const opt = cfgTelemetryKey.querySelector(`option[value="${telemetryKey}"]`);
        if (!opt) {
            // We can't pre-select without knowing asset/device chain easily
            // Just reset; user can re-select if needed
            cfgTelemetryKey.value = '';
        } else {
            cfgTelemetryKey.value = telemetryKey;
        }
    }

    openSettingsPanel();
}

// ─── Widget-type-specific settings visibility ────────────────────────────────
// Groups in the settings panel declare data-for-types="type_a,type_b".
// Only the groups matching the selected widget type are shown.
function applyTypeSpecificVisibility(type) {
    document.querySelectorAll('[data-for-types]').forEach(group => {
        const types = (group.dataset.forTypes || '')
            .split(',')
            .map(t => t.trim())
            .filter(Boolean);
        group.style.display = types.includes(type) ? '' : 'none';
    });

    const badge = document.getElementById('settings-widget-type-badge');
    if (badge) {
        const label = (WIDGET_DEFS[type] && WIDGET_DEFS[type].label) || type || '';
        badge.textContent = label;
        badge.style.display = label ? '' : 'none';
    }
}

// Load widget-specific values (stored on the element's dataset) into the form
function populateTypeSpecificFields(el) {
    const setVal = (id, value, fallback) => {
        const node = document.getElementById(id);
        if (node) node.value = (value !== undefined && value !== null && value !== '') ? value : fallback;
    };

    setVal('cfg-unit',       el.dataset.unit,       '');
    setVal('cfg-min',        el.dataset.min,        '0');
    setVal('cfg-max',        el.dataset.max,        '100');
    setVal('cfg-time-range', el.dataset.timeRange,  '1h');
    setVal('cfg-row-limit',  el.dataset.rowLimit,   '10');
    setVal('cfg-severity',   el.dataset.severity,   'all');
    setVal('cfg-max-alerts', el.dataset.maxAlerts,  '5');
}

// Is this form field inside a group that is currently visible for the type?
function isTypeSpecificFieldVisible(node) {
    const group = node.closest('[data-for-types]');
    return !group || group.style.display !== 'none';
}

// Widget-specific fields that should be persisted with the widget
const TYPE_SPECIFIC_FIELDS = [
    { datasetKey: 'unit',       elementId: 'cfg-unit',       configKey: 'unit' },
    { datasetKey: 'min',        elementId: 'cfg-min',        configKey: 'min' },
    { datasetKey: 'max',        elementId: 'cfg-max',        configKey: 'max' },
    { datasetKey: 'timeRange',  elementId: 'cfg-time-range', configKey: 'time_range' },
    { datasetKey: 'rowLimit',   elementId: 'cfg-row-limit',  configKey: 'row_limit' },
    { datasetKey: 'severity',   elementId: 'cfg-severity',   configKey: 'severity' },
    { datasetKey: 'maxAlerts',  elementId: 'cfg-max-alerts', configKey: 'max_alerts' },
];

// ─── Open / Close right drawer ────────────────────────────────────────────────
function setDrawerMode(mode) {
    const panel = document.getElementById('db-right-panel');
    if (!panel) return;
    panel.classList.toggle('mode-catalog', mode === 'catalog');
    panel.classList.toggle('mode-settings', mode === 'settings');
}

function openDrawer(mode) {
    const panel = document.getElementById('db-right-panel');
    if (!panel) return;
    panel.classList.add('open');
    setDrawerMode(mode || 'catalog');
    requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
}

function closeDrawer() {
    const panel = document.getElementById('db-right-panel');
    if (panel) panel.classList.remove('open');
    if (selectedWidgetEl) selectedWidgetEl.classList.remove('selected');
    selectedWidgetEl = null;
    requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
}

function openSettingsPanel() {
    openDrawer('settings');
}

function closeSettingsPanel() {
    closeDrawer();
}

// ─── Apply settings to the selected widget ────────────────────────────────────
function applySettings() {
    if (!selectedWidgetEl) return;

    const title   = document.getElementById('cfg-title').value.trim() || 'Widget';
    const color   = document.querySelector('.db-color-swatch.active')?.dataset.color || '#6366f1';
    const refresh = document.getElementById('cfg-refresh').value;
    const telemetryKeyId = document.getElementById('cfg-telemetry-key').value;
    const colsBtn  = document.querySelector('.db-size-btn.active');
    const cols     = colsBtn ? parseInt(colsBtn.dataset.cols) : null;

    // Update dataset
    selectedWidgetEl.dataset.title   = title;
    selectedWidgetEl.dataset.color   = color;
    selectedWidgetEl.dataset.refresh = refresh;
    if (telemetryKeyId) selectedWidgetEl.dataset.telemetryKey = telemetryKeyId;

    // Data source labels — shown as the Sensor Table columns
    const captureLabel = (id, dsIdKey, dsNameKey) => {
        const sel = document.getElementById(id);
        if (sel && sel.value) {
            selectedWidgetEl.dataset[dsIdKey]   = sel.value;
            selectedWidgetEl.dataset[dsNameKey] = sel.selectedOptions[0]?.text || '';
        }
    };
    captureLabel('cfg-asset',        'assetId',    'assetName');
    captureLabel('cfg-device',       'deviceId',   'deviceName');
    captureLabel('cfg-telemetry-key','telemetryKey','sensorName');

    // Widget-specific fields — only the ones visible for this widget type
    TYPE_SPECIFIC_FIELDS.forEach(({ datasetKey, elementId }) => {
        const node = document.getElementById(elementId);
        if (node && isTypeSpecificFieldVisible(node)) {
            selectedWidgetEl.dataset[datasetKey] = node.value;
        }
    });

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

    markUnsaved();
    showToast('Widget updated — remember to Save Layout!', '#6366f1');
}

// ─── Delete widget ─────────────────────────────────────────────────────────────
function deleteWidget(id) {
    if (!confirm('Remove this widget from the dashboard?\n(Changes are applied after you click Save Layout)')) return;

    const el = document.querySelector(`.grid-stack-item[data-widget-id="${id}"]`);
    if (!el) return;

    if (el === selectedWidgetEl) closeSettingsPanel();

    // Destroy chart
    if (chartInstances[id]) {
        chartInstances[id].destroy();
        delete chartInstances[id];
    }

    // Removed from canvas only — save_layout() deletes it server-side
    // when the layout is saved (widgets missing from the payload are dropped).
    grid.removeWidget(el);
    markUnsaved();
    showToast('Widget removed — remember to Save Layout!', '#f59e0b');

    // Show empty state if no widgets left
    if (grid.engine.nodes.length === 0) {
        document.getElementById('empty-state-msg').style.display = '';
    }
}

// ─── Save Layout — bulk upsert all widgets ────────────────────────────────────
function saveLayout() {
    const nodes = grid.engine.nodes;
    if (nodes.length === 0 && !isDirty) {
        showToast('No widgets to save.', '#f59e0b');
        return;
    }
    // Empty payload + dirty state = user deleted everything → persist the wipe
    // (save_layout drops any DB widget missing from the payload).

    // Collect all widget data
    const payload = nodes.map(n => {
        const el = n.el;
        const config = {};
        TYPE_SPECIFIC_FIELDS.forEach(({ datasetKey, configKey }) => {
            if (el.dataset[datasetKey] !== undefined) config[configKey] = el.dataset[datasetKey];
        });
        return {
            id:              el.dataset.widgetId,      // tmp_x or real UUID
            widget_type:     el.dataset.type,
            title:           el.dataset.title   || el.querySelector('.widget-title')?.textContent || 'Widget',
            telemetry_key:   el.dataset.telemetryKey || null,
            color:           el.dataset.color   || '#6366f1',
            refresh_interval: el.dataset.refresh || '30',
            config:          config,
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
            setUnsavedChanges(false);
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

// ─── Asset / Device / Telemetry Key cascade ────────────────────────────────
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

function loadTelemetryKeys(deviceId) {
    fetch(`/iot/dashboards/ajax/telemetry-keys/${deviceId}/`)
        .then(r => r.json())
        .then(data => {
            const sel = document.getElementById('cfg-telemetry-key');
            data.telemetry_keys.forEach(k => {
                sel.options.add(new Option(k.key_name, k.id));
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
    container.classList.remove('align-top');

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
        container.classList.add('align-top');
        const cell = v => escHtml(v || '—');
        const th = (label, align) =>
            `<th style="padding:4px 6px;text-align:${align};color:#94a3b8;white-space:nowrap">${label}</th>`;
        const td = (value, align) =>
            `<td style="padding:4px 6px;text-align:${align}">${cell(value)}</td>`;
        container.innerHTML = `
            <table style="width:100%;font-size:0.75rem;border-collapse:collapse">
                <thead><tr style="border-bottom:1px solid #e2e8f0">
                    ${th('Asset', 'left')}
                    ${th('Device', 'left')}
                    ${th('Sensor', 'left')}
                    ${th('Time', 'left')}
                    ${th('Value', 'right')}
                </tr></thead>
                <tbody>
                    <tr>
                        ${td(el.dataset.assetName, 'left')}
                        ${td(el.dataset.deviceName, 'left')}
                        ${td(el.dataset.sensorName, 'left')}
                        ${td('', 'left')}
                        ${td('', 'right')}
                    </tr>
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

    // ApexCharts for line_chart, bar_chart, gauge
    container.innerHTML = '';

    if (typeof ApexCharts === 'undefined') {
        container.innerHTML =
            '<div style="font-size:.72rem;color:#94a3b8;text-align:center">Chart library not loaded</div>';
        return;
    }

    const isGauge = type === 'gauge';
    const isBar   = type === 'bar_chart';
    const dark    = document.body.classList.contains('theme-dark');
    const themeMode  = dark ? 'dark' : 'light';
    const gridColor  = dark ? 'rgba(148,163,184,0.15)' : '#f1f5f9';
    const trackColor = dark ? '#2D2D44' : '#e2e8f0';
    const labelColor = '#94a3b8';

    const sampleData   = [14, 28, 19, 37, 22, 45, 31];
    const sampleLabels = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

    let options;

    if (isGauge) {
        // Range from widget settings (data-min / data-max)
        const gMin = parseFloat(el.dataset.min);
        const gMax = parseFloat(el.dataset.max);
        const min  = Number.isFinite(gMin) ? gMin : 0;
        const max  = Number.isFinite(gMax) && gMax > min ? gMax : 100;
        const raw  = min + (max - min) * 0.65;              // sample reading
        const pct  = ((raw - min) / (max - min)) * 100;
        const unit = el.dataset.unit || '';
        const shown = Number.isInteger(raw) ? raw : raw.toFixed(1);

        options = {
            series: [pct],
            chart: {
                type: 'radialBar',
                height: '100%',
                autoSize: true,
                toolbar: { show: false },
                background: 'transparent',
                animations: { animateGrow: true, easing: 'easeinout', speed: 500 },
            },
            plotOptions: {
                radialBar: {
                    startAngle: -90,
                    endAngle: 90,
                    hollow: { size: '58%', background: 'transparent' },
                    track: { background: trackColor, strokeWidth: '92%', margin: 0 },
                    dataLabels: {
                        name: { show: false },
                        value: {
                            show: true,
                            fontSize: '19px',
                            fontWeight: 700,
                            color: color,
                            offsetY: 4,
                            formatter: () => unit ? `${shown} ${unit}` : String(shown),
                        },
                    },
                },
            },
            labels: [''],
            colors: [color],
            theme: { mode: themeMode },
            tooltip: { theme: themeMode },
        };
    } else {
        options = {
            chart: {
                type: isBar ? 'bar' : 'area',
                height: '100%',
                autoSize: true,
                toolbar: { show: false },
                background: 'transparent',
                zoom: { enabled: false },
                animations: { easing: 'easeinout', speed: 450 },
                fontFamily: 'inherit',
            },
            series: [{ name: el.dataset.title || 'Sensor', data: sampleData }],
            colors: [color],
            dataLabels: { enabled: false },
            stroke: isBar ? { width: 0 } : { curve: 'smooth', width: 2.5 },
            fill: {
                type: 'gradient',
                gradient: isBar
                    ? { shade: 'dark', opacityFrom: 0.9, opacityTo: 0.35 }
                    : { shadeIntensity: 1, opacityFrom: 0.38, opacityTo: 0.02, stops: [0, 85, 100] },
            },
            plotOptions: isBar ? { bar: { borderRadius: 4, columnWidth: '55%' } } : {},
            grid: { borderColor: gridColor, strokeDashArray: 3, padding: { left: 2, right: 6, top: 0 } },
            xaxis: {
                categories: sampleLabels,
                labels: { style: { fontSize: '9px', colors: labelColor } },
                axisBorder: { show: false },
                axisTicks: { show: false },
                crosshairs: { show: false },
            },
            yaxis: { labels: { show: false }, forceNiceScale: true },
            legend: { show: false },
            markers: { size: 0, hover: { size: 5 } },
            theme: { mode: themeMode },
            tooltip: { theme: themeMode },
        };
    }

    const chart = new ApexCharts(container, options);
    chartInstances[id] = chart;
    chart.render();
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
