// Ulfberht-only Heimdallr view inside Ragnar Mesh.
let _redHeimdallrTimer = null;
let _redHeimdallrIntel = [];
let _redHeimdallrIntelLoaded = false;
let _redHeimdallrIntelAvailable = false;
let _redHeimdallrManufacturerDatabase = null;
let _redHeimdallrTransitions = {available: false, transitions: []};
let _redHeimdallrIntelSelected = '';
let _redHeimdallrIntelRunFocus = '';
let _redHeimdallrReconViews = [];
let _redHeimdallrReconViewsLoaded = false;
const _redHeimdallrReconViewsKey = 'heimdallr.recon.savedViews.v1';
let _redHeimdallrIntelViews = [];
let _redHeimdallrIntelViewsLoaded = false;
const _redHeimdallrIntelViewsKey = 'heimdallr.targetIntel.savedViews.v1';
const _redHeimdallrSelection = {
    aps: [], clients: [], bssid: '', client: '', siblings: false, broadcast: false
};

function _redHeimdallrAge(seconds) {
    if (typeof seconds !== 'number') return 'unknown';
    if (seconds < 60) return seconds + 's ago';
    if (seconds < 3600) return Math.floor(seconds / 60) + 'm ago';
    if (seconds < 86400) return Math.floor(seconds / 3600) + 'h ago';
    return Math.floor(seconds / 86400) + 'd ago';
}

function _redHeimdallrBand(channel) {
    const number = Number(channel);
    if (channel === null || channel === undefined || channel === '' || !Number.isFinite(number)) return 'band unknown';
    return number <= 14 ? '2.4 GHz' : '5 GHz';
}

function _redHeimdallrManufacturer(ap) {
    if (ap && ap.manufacturer_status === 'locally_administered') return 'Locally administered · manufacturer unknown';
    if (ap && ap.manufacturer_status === 'matched' && ap.manufacturer) return `Likely manufacturer: ${ap.manufacturer}`;
    return 'Manufacturer unknown';
}

function _redHeimdallrTile(label, value, detail) {
    return `<div class="bg-slate-900/50 rounded-lg p-3">
        <div class="text-xs uppercase tracking-wide text-gray-500">${escapeHtml(label)}</div>
        <div class="text-lg font-semibold text-gray-100 mt-1">${escapeHtml(String(value))}</div>
        ${detail ? `<div class="text-xs text-gray-500 mt-1">${escapeHtml(detail)}</div>` : ''}
    </div>`;
}

function _redHeimdallrEmpty(message) {
    return `<div class="p-4 text-gray-500">${escapeHtml(message)}</div>`;
}

function _redHeimdallrSelectedAp() {
    return _redHeimdallrSelection.aps.find(ap => ap.bssid === _redHeimdallrSelection.bssid) || null;
}

function _redHeimdallrReconFilterValues() {
    const value = id => {
        const control = document.getElementById(id);
        return control ? control.value : '';
    };
    return {
        query: value('red-heimdallr-ap-search').trim(),
        band: value('red-heimdallr-ap-band'),
        security: value('red-heimdallr-ap-security'),
        age: value('red-heimdallr-ap-age') || 'all'
    };
}

function _redHeimdallrFilteredAps() {
    const filters = _redHeimdallrReconFilterValues();
    const query = filters.query.toLocaleLowerCase();
    return _redHeimdallrSelection.aps.filter(ap => {
        if (query && ![ap.ssid, ap.bssid, ap.manufacturer].some(value => String(value || '').toLocaleLowerCase().includes(query))) return false;
        if (filters.band && _redHeimdallrBand(ap.channel) !== filters.band) return false;
        const security = String(ap.security || 'unknown').trim() || 'unknown';
        if (filters.security && security.toLocaleLowerCase() !== filters.security.toLocaleLowerCase()) return false;
        const age = ap.age_seconds;
        if (filters.age === 'unknown') return age === null || age === undefined || typeof age !== 'number';
        if (filters.age === '5m') return typeof age === 'number' && age <= 300;
        if (filters.age === '1h') return typeof age === 'number' && age <= 3600;
        if (filters.age === '24h') return typeof age === 'number' && age <= 86400;
        if (filters.age === 'older') return typeof age === 'number' && age > 86400;
        return true;
    });
}

function _redHeimdallrReconViewMessage(message) {
    const box = document.getElementById('red-heimdallr-ap-view-message');
    if (box) box.textContent = message || '';
}

function _redHeimdallrPersistReconViews() {
    try {
        window.localStorage.setItem(_redHeimdallrReconViewsKey, JSON.stringify(_redHeimdallrReconViews));
        return true;
    } catch (error) {
        _redHeimdallrReconViewMessage('Saved views could not be stored in this browser.');
        return false;
    }
}

function _redHeimdallrRenderReconViews() {
    const select = document.getElementById('red-heimdallr-ap-view-select');
    if (!select) return;
    const current = select.value;
    select.innerHTML = '<option value="">Saved views…</option>' + _redHeimdallrReconViews.map(view =>
        `<option value="${escapeHtml(view.id)}">${escapeHtml(view.name)}</option>`).join('');
    select.value = _redHeimdallrReconViews.some(view => view.id === current) ? current : '';
    const remove = document.getElementById('red-heimdallr-ap-view-delete');
    if (remove) remove.disabled = !select.value;
}

function _redHeimdallrLoadReconViews() {
    if (_redHeimdallrReconViewsLoaded) return;
    _redHeimdallrReconViewsLoaded = true;
    try {
        const raw = window.localStorage.getItem(_redHeimdallrReconViewsKey);
        const parsed = raw ? JSON.parse(raw) : [];
        _redHeimdallrReconViews = Array.isArray(parsed) ? parsed.filter(view =>
            view && typeof view.id === 'string' && typeof view.name === 'string' && view.filters &&
            typeof view.filters.query === 'string' && typeof view.filters.band === 'string' &&
            typeof view.filters.security === 'string' && typeof view.filters.age === 'string').slice(0, 30) : [];
    } catch (error) {
        _redHeimdallrReconViews = [];
        _redHeimdallrReconViewMessage('Saved views are unavailable in this browser.');
    }
    _redHeimdallrRenderReconViews();
}

function redHeimdallrSaveReconView() {
    _redHeimdallrLoadReconViews();
    const nameControl = document.getElementById('red-heimdallr-ap-view-name');
    const name = nameControl ? nameControl.value.trim() : '';
    if (!name) {
        _redHeimdallrReconViewMessage('Enter a name for this saved view.');
        if (nameControl) nameControl.focus();
        return;
    }
    const existing = _redHeimdallrReconViews.find(view => view.name.toLocaleLowerCase() === name.toLocaleLowerCase());
    if (!existing && _redHeimdallrReconViews.length >= 30) {
        _redHeimdallrReconViewMessage('This browser already has 30 saved views. Delete one before adding another.');
        return;
    }
    const view = {id: existing ? existing.id : 'view-' + Date.now(), name, filters: _redHeimdallrReconFilterValues()};
    if (existing) _redHeimdallrReconViews = _redHeimdallrReconViews.map(item => item.id === existing.id ? view : item);
    else _redHeimdallrReconViews.push(view);
    if (!_redHeimdallrPersistReconViews()) return;
    _redHeimdallrRenderReconViews();
    const select = document.getElementById('red-heimdallr-ap-view-select');
    if (select) {
        select.value = view.id;
        const remove = document.getElementById('red-heimdallr-ap-view-delete');
        if (remove) remove.disabled = false;
    }
    _redHeimdallrReconViewMessage(existing ? 'Saved view updated.' : 'Saved view added on this browser.');
}

function redHeimdallrLoadReconView(id) {
    _redHeimdallrLoadReconViews();
    const view = _redHeimdallrReconViews.find(item => item.id === id);
    if (!view) return;
    const values = {
        'red-heimdallr-ap-search': view.filters.query,
        'red-heimdallr-ap-band': view.filters.band,
        'red-heimdallr-ap-security': view.filters.security,
        'red-heimdallr-ap-age': view.filters.age
    };
    Object.keys(values).forEach(key => {
        const control = document.getElementById(key);
        if (control) control.value = values[key];
    });
    _redHeimdallrReconViewMessage('Saved view loaded. The selected radio and action scope were not changed.');
    _redHeimdallrRenderSelection();
}

function redHeimdallrDeleteReconView() {
    _redHeimdallrLoadReconViews();
    const select = document.getElementById('red-heimdallr-ap-view-select');
    const id = select ? select.value : '';
    if (!id) return;
    _redHeimdallrReconViews = _redHeimdallrReconViews.filter(view => view.id !== id);
    if (!_redHeimdallrPersistReconViews()) return;
    _redHeimdallrRenderReconViews();
    _redHeimdallrReconViewMessage('Saved view deleted. Current filters remain in place.');
}

function redHeimdallrClearReconFilters() {
    ['red-heimdallr-ap-search', 'red-heimdallr-ap-band', 'red-heimdallr-ap-security'].forEach(id => {
        const control = document.getElementById(id);
        if (control) control.value = '';
    });
    const age = document.getElementById('red-heimdallr-ap-age');
    if (age) age.value = 'all';
    const saved = document.getElementById('red-heimdallr-ap-view-select');
    if (saved) saved.value = '';
    _redHeimdallrReconViewMessage('Filters cleared. The selected radio and action scope were not changed.');
    _redHeimdallrRenderSelection();
}

function _redHeimdallrSyncSecurityOptions() {
    const select = document.getElementById('red-heimdallr-ap-security');
    if (!select) return;
    const selected = select.value;
    const values = Array.from(new Set(_redHeimdallrSelection.aps.map(ap =>
        String(ap.security || 'unknown').trim() || 'unknown'))).sort((a, b) => a.localeCompare(b));
    if (selected && !values.some(value => value.toLocaleLowerCase() === selected.toLocaleLowerCase())) values.unshift(selected);
    select.innerHTML = '<option value="">All security</option>' + values.map(value =>
        `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join('');
    select.value = selected;
}

function _redHeimdallrScopedAps() {
    const selected = _redHeimdallrSelectedAp();
    if (!selected) return [];
    if (!_redHeimdallrSelection.siblings) return [selected];
    if (!selected.ssid_known) return [selected];
    return _redHeimdallrSelection.aps.filter(ap => ap.ssid_known && ap.ssid === selected.ssid);
}

function _redHeimdallrScopedClients() {
    const selected = _redHeimdallrSelectedAp();
    if (!selected) return [];
    const bssids = new Set(_redHeimdallrScopedAps().map(ap => ap.bssid));
    const unique = new Map();
    _redHeimdallrSelection.clients.forEach(client => {
        const inScope = bssids.has(client.bssid) ||
            (selected.ssid_known && !client.bssid && client.ssid && client.ssid === selected.ssid);
        if (inScope && client.mac && !unique.has(client.mac)) unique.set(client.mac, client);
    });
    return Array.from(unique.values());
}

function redHeimdallrToggleGroup(button) {
    const rows = button && button.nextElementSibling;
    if (!rows) return;
    const opening = rows.classList.contains('hidden');
    rows.classList.toggle('hidden', !opening);
    button.setAttribute('aria-expanded', opening ? 'true' : 'false');
}

function redHeimdallrChooseAp(bssid) {
    _redHeimdallrSelection.bssid = bssid;
    if (_redHeimdallrSelection.client && !_redHeimdallrScopedClients().some(c => c.mac === _redHeimdallrSelection.client)) {
        _redHeimdallrSelection.client = '';
    }
    _redHeimdallrRenderSelection();
}

function redHeimdallrChooseClient(mac) {
    if (_redHeimdallrSelection.broadcast) return;
    _redHeimdallrSelection.client = mac;
    _redHeimdallrRenderSelection();
}

function redHeimdallrScopeChanged() {
    const control = document.getElementById('red-heimdallr-siblings');
    _redHeimdallrSelection.siblings = !!(control && control.checked);
    if (_redHeimdallrSelection.client && !_redHeimdallrScopedClients().some(c => c.mac === _redHeimdallrSelection.client)) {
        _redHeimdallrSelection.client = '';
    }
    _redHeimdallrRenderSelection();
}

function redHeimdallrBroadcastChanged() {
    const control = document.getElementById('red-heimdallr-broadcast');
    _redHeimdallrSelection.broadcast = !!(control && control.checked);
    if (_redHeimdallrSelection.broadcast) _redHeimdallrSelection.client = '';
    _redHeimdallrRenderSelection();
}

function _redHeimdallrRenderSelection() {
    const apBox = document.getElementById('red-heimdallr-aps');
    const clientBox = document.getElementById('red-heimdallr-clients');
    const apCount = document.getElementById('red-heimdallr-ap-count');
    const clientCount = document.getElementById('red-heimdallr-client-count');
    const subtitle = document.getElementById('red-heimdallr-client-subtitle');
    const context = document.getElementById('red-heimdallr-client-context');
    const selected = _redHeimdallrSelectedAp();
    if (!apBox || !clientBox) return;

    _redHeimdallrLoadReconViews();
    _redHeimdallrSyncSecurityOptions();
    const allAps = _redHeimdallrSelection.aps;
    const visibleAps = _redHeimdallrFilteredAps();
    const selectedVisible = visibleAps.some(ap => ap.bssid === _redHeimdallrSelection.bssid);
    const selectedPinned = document.getElementById('red-heimdallr-ap-selected');
    if (selectedPinned) {
        if (selected && !selectedVisible) {
            selectedPinned.classList.remove('hidden');
            selectedPinned.innerHTML = `<div class="flex flex-wrap items-center justify-between gap-2"><span><b>Selected radio (outside current filters):</b> ${escapeHtml(selected.ssid || '(hidden or unknown)')} · ${escapeHtml(selected.bssid)} · ${escapeHtml(_redHeimdallrBand(selected.channel))} ch ${escapeHtml(String(selected.channel ?? '?'))}</span><button type="button" onclick="redHeimdallrClearReconFilters()" class="underline text-sky-300">Clear filters to show</button></div>`;
        } else {
            selectedPinned.classList.add('hidden');
            selectedPinned.textContent = '';
        }
    }

    const groups = new Map();
    visibleAps.forEach(ap => {
        const name = ap.ssid_known ? ap.ssid : `(hidden or unknown) · ${ap.bssid}`;
        const key = ap.ssid_known ? `ssid:${ap.ssid}` : `bssid:${ap.bssid}`;
        if (!groups.has(key)) groups.set(key, {name, radios: []});
        groups.get(key).radios.push(ap);
    });
    const groupEntries = Array.from(groups.entries());
    const allGroups = new Set(allAps.map(ap => ap.ssid_known ? `ssid:${ap.ssid}` : `bssid:${ap.bssid}`));
    const filters = _redHeimdallrReconFilterValues();
    const filtersActive = !!(filters.query || filters.band || filters.security || filters.age !== 'all');
    if (apCount) apCount.textContent = filtersActive
        ? `${groupEntries.length}/${allGroups.size} groups · ${visibleAps.length}/${allAps.length} radios`
        : `${allGroups.size} groups · ${allAps.length} radios`;
    if (apCount) {
        const database = _redHeimdallrManufacturerDatabase;
        apCount.title = database && database.available
            ? `${database.source} · snapshot ${database.generated} · ${database.records} prefixes`
            : 'IEEE manufacturer snapshot unavailable';
    }
    apBox.innerHTML = groupEntries.length ? groupEntries.map(([, group], groupIndex) => {
        const {name: ssid, radios} = group;
        const expanded = radios.some(ap => ap.bssid === _redHeimdallrSelection.bssid) || (!selected && groupIndex === 0);
        const radioRows = radios.map(ap => {
            const checked = ap.bssid === _redHeimdallrSelection.bssid;
            const band = _redHeimdallrBand(ap.channel);
            const age = _redHeimdallrAge(ap.age_seconds);
            return `<label class="flex items-center gap-3 rounded-lg border px-3 py-3 cursor-pointer ${checked ? 'border-blue-500 bg-blue-950/40' : 'border-transparent hover:bg-slate-800/70'}">
                <input type="radio" name="red-heimdallr-radio" value="${escapeHtml(ap.bssid)}" ${checked ? 'checked' : ''} onchange="redHeimdallrChooseAp(this.value)" class="accent-blue-500">
                <span class="min-w-0 flex-1"><span class="font-semibold">${escapeHtml(band)}</span><span class="text-xs text-teal-300 ml-2">● ${escapeHtml(age)}</span><span class="block text-xs text-gray-400 font-mono mt-1">${escapeHtml(ap.bssid)} · ch ${escapeHtml(String(ap.channel ?? '?'))} · ${escapeHtml(ap.security || 'unknown')} · PMF ${escapeHtml(ap.pmf_label || 'unknown')}</span><span class="block text-xs text-gray-400 mt-1">${escapeHtml(_redHeimdallrManufacturer(ap))}</span></span>
                <span class="text-xs text-gray-400 whitespace-nowrap">${ap.rssi == null ? '?' : escapeHtml(String(ap.rssi) + ' dBm')}</span>
            </label>`;
        }).join('');
        return `<div class="rounded-lg border border-slate-700 overflow-hidden">
            <button type="button" onclick="redHeimdallrToggleGroup(this)" aria-expanded="${expanded ? 'true' : 'false'}" class="w-full flex items-center justify-between gap-3 px-3 py-3 bg-slate-800/70 hover:bg-slate-700/70 text-left">
                <span class="font-semibold">${expanded ? '⌄' : '›'} ${escapeHtml(ssid)}</span><span class="text-xs text-gray-400">${radios.length} ${radios.length === 1 ? 'radio' : 'radios'}</span>
            </button><div class="${expanded ? '' : 'hidden'} p-1 space-y-1">${radioRows}</div>
        </div>`;
    }).join('') : allAps.length
        ? `<div class="p-3 text-gray-400">No radios match these filters. <button type="button" onclick="redHeimdallrClearReconFilters()" class="underline text-sky-300">Clear filters</button></div>`
        : _redHeimdallrEmpty('No access points have been observed yet.');

    const scopeAps = _redHeimdallrScopedAps();
    const clients = _redHeimdallrScopedClients();
    if (subtitle) subtitle.textContent = selected
        ? `Observed for ${selected.ssid || '(hidden or unknown)'} · ${_redHeimdallrSelection.siblings && selected.ssid_known ? 'all observed radios' : 'selected radio'}`
        : 'Choose an access point radio.';
    if (context) context.textContent = !selected ? 'Select a radio to review its client observations.'
        : (_redHeimdallrSelection.siblings && selected.ssid_known)
            ? `Showing observations across radios for ${selected.ssid || '(hidden or unknown)'}`
            : `Showing client observations for ${selected.bssid} · channel ${selected.channel ?? '?'}`;
    if (clientCount) clientCount.textContent = `${clients.length} ${clients.length === 1 ? 'client' : 'clients'} shown`;
    clientBox.innerHTML = !selected ? _redHeimdallrEmpty('Select an access point radio to see observed clients.')
        : clients.length ? clients.map(client => {
            const checked = client.mac === _redHeimdallrSelection.client;
            const observedAp = _redHeimdallrSelection.aps.find(ap => ap.bssid === client.bssid);
            return `<label class="flex items-center gap-3 rounded-lg border px-3 py-3 cursor-pointer ${checked ? 'border-blue-500 bg-blue-950/40' : 'border-transparent hover:bg-slate-800/70'} ${_redHeimdallrSelection.broadcast ? 'opacity-50' : ''}">
                <input type="radio" name="red-heimdallr-client" value="${escapeHtml(client.mac)}" ${checked ? 'checked' : ''} ${_redHeimdallrSelection.broadcast ? 'disabled' : ''} onchange="redHeimdallrChooseClient(this.value)" class="accent-blue-500">
                <span class="min-w-0 flex-1"><span class="font-semibold text-sm">${escapeHtml(client.display_name || client.mac)}</span>${client.display_name ? `<span class="block font-mono text-xs text-gray-400">${escapeHtml(client.mac)}</span>` : ''}<span class="block text-xs text-gray-400 mt-1">${escapeHtml(client.security || 'unknown')} · last observed ${observedAp ? `on ${observedAp.bssid} · ch ${observedAp.channel ?? '?'}` : 'on an unknown AP'}</span></span>
                <span class="text-xs text-gray-400 whitespace-nowrap">${escapeHtml(_redHeimdallrAge(client.age_seconds))}</span>
            </label>`;
        }).join('') : _redHeimdallrEmpty('No client observations are recorded for this radio scope.');

    const siblingControl = document.getElementById('red-heimdallr-siblings');
    const broadcastControl = document.getElementById('red-heimdallr-broadcast');
    if (siblingControl) siblingControl.checked = _redHeimdallrSelection.siblings;
    if (broadcastControl) broadcastControl.checked = _redHeimdallrSelection.broadcast;

    const sumSsid = document.getElementById('red-heimdallr-sum-ssid');
    const sumRadio = document.getElementById('red-heimdallr-sum-radio');
    const sumClient = document.getElementById('red-heimdallr-sum-client');
    const continueButton = document.getElementById('red-heimdallr-continue');
    const message = document.getElementById('red-heimdallr-handoff-msg');
    if (sumSsid) sumSsid.textContent = selected ? (selected.ssid || '(hidden or unknown)') : 'Choose an AP';
    if (sumRadio) sumRadio.textContent = !selected ? 'Choose a radio' : (_redHeimdallrSelection.siblings && scopeAps.length > 1)
        ? `Run on ${selected.bssid} ch ${selected.channel ?? '?'} · ${scopeAps.length} radio${scopeAps.length === 1 ? '' : 's'} in view`
        : `${selected.bssid} · ${_redHeimdallrBand(selected.channel)} ch ${selected.channel ?? '?'}`;
    if (sumClient) sumClient.textContent = _redHeimdallrSelection.broadcast ? 'Broadcast' : (_redHeimdallrSelection.client || 'Choose a client');
    const ready = !!selected && (_redHeimdallrSelection.broadcast || !!_redHeimdallrSelection.client);
    if (continueButton) continueButton.disabled = !ready;
    if (message) message.textContent = !selected ? 'Select a radio to begin.' : (!_redHeimdallrSelection.broadcast && !_redHeimdallrSelection.client
            ? 'Choose one observed client or explicitly select Broadcast client.'
            : (_redHeimdallrSelection.siblings && !selected.ssid_known
                ? 'This radio has no known SSID, so sibling radios cannot be matched. The Engagements form will use this BSSID only.'
                : (_redHeimdallrSelection.siblings && scopeAps.length > 1
                ? 'Sibling radios are included for review; the Engagements run will target only the selected BSSID. Continuing only prepares the form.'
                : 'Continuing only prepares the Engagements form. It does not start a run.')));
}

function redHeimdallrContinue() {
    const selected = _redHeimdallrSelectedAp();
    if (!selected || (!_redHeimdallrSelection.broadcast && !_redHeimdallrSelection.client)) return;
    const relatedRadios = _redHeimdallrScopedAps().map(ap => ({
        bssid: ap.bssid, channel: ap.channel, ssid: ap.ssid || ''
    }));
    window._redHeimdallrPendingSelection = {
        ssid: selected.ssid || '', bssid: selected.bssid, channel: selected.channel,
        client: _redHeimdallrSelection.client, broadcast: _redHeimdallrSelection.broadcast,
        related_radios: relatedRadios
    };
    showTab('engagements');
    if (typeof ulfApplyPendingHeimdallrSelection === 'function') ulfApplyPendingHeimdallrSelection();
    if (typeof ulfLoadPlaybooks === 'function' && (!Array.isArray(ulfPlaybooks) || !ulfPlaybooks.length)) ulfLoadPlaybooks();
}

function _redHeimdallrRender(data) {
    const sensor = data.sensor || {};
    const status = document.getElementById('red-heimdallr-status');
    const apBox = document.getElementById('red-heimdallr-aps');
    const clientBox = document.getElementById('red-heimdallr-clients');
    if (!status || !apBox || !clientBox) return;

    const sensorState = !data.installed ? 'No bridge status yet'
        : sensor.connected ? 'Connected'
            : sensor.stale ? 'Bridge data is stale' : (sensor.state || 'Unknown');
    const listening = sensor.focus_channel
        ? `focused on channel ${sensor.focus_channel}`
        : (sensor.channel_count ? `hopping ${sensor.channel_count} channels` : 'channel plan unavailable');
    status.innerHTML = [
        _redHeimdallrTile('Sensor', sensorState, sensor.node || 'Heimdallr'),
        _redHeimdallrTile('Bridge / firmware / Heimdallr Patch', `${sensor.bridge_version || 'unknown'} / ${sensor.firmware_version || 'unknown'} / ${sensor.patch_version || 'unknown'}`, sensor.chip || ''),
        _redHeimdallrTile('Last heard', _redHeimdallrAge(sensor.age_seconds), listening),
        _redHeimdallrTile('Observed activity', `${sensor.management_frames || 0} management frames`, `${sensor.deauth_frames || 0} deauth/disassoc · ${sensor.dropped_frames || 0} dropped`),
    ].join('');

    _redHeimdallrSelection.aps = Array.isArray(data.aps) ? data.aps : [];
    _redHeimdallrSelection.clients = Array.isArray(data.clients) ? data.clients : [];
    if (_redHeimdallrSelection.bssid && !_redHeimdallrSelectedAp()) {
        _redHeimdallrSelection.bssid = '';
        _redHeimdallrSelection.client = '';
    }
    if (_redHeimdallrSelection.client && !_redHeimdallrScopedClients().some(c => c.mac === _redHeimdallrSelection.client)) {
        _redHeimdallrSelection.client = '';
    }
    _redHeimdallrRenderSelection();
}

function loadRedHeimdallr(force) {
    const status = document.getElementById('red-heimdallr-status');
    if (!status) return;
    if (force) status.innerHTML = '<div class="col-span-full text-sm text-gray-400">Refreshing Heimdallr data…</div>';
    fetch('/api/ulfberht/heimdallr', { cache: 'no-store' })
        .then(response => {
            if (!response.ok) throw new Error('Heimdallr data is unavailable (' + response.status + ').');
            return response.json();
        })
        .then(data => {
            data = data || {};
            _redHeimdallrManufacturerDatabase = data.manufacturer_database || null;
            _redHeimdallrRender(data);
        })
        .catch(error => {
            status.innerHTML = `<div class="col-span-full text-sm text-amber-300">${escapeHtml(error.message || 'Could not load Heimdallr data.')}</div>`;
        });
}

function redHeimdallrStartPolling() {
    redHeimdallrStopPolling();
    loadRedHeimdallr(true);
    _redHeimdallrTimer = setInterval(() => {
        const view = document.getElementById('mesh-view-heimdallr');
        if (view && !view.classList.contains('hidden') && !document.hidden) loadRedHeimdallr(false);
    }, 15000);
}

function redHeimdallrStopPolling() {
    if (_redHeimdallrTimer) {
        clearInterval(_redHeimdallrTimer);
        _redHeimdallrTimer = null;
    }
}

function redHeimdallrShowSection(section) {
    const names = ['recon', 'intel', 'actions', 'settings'];
    if (!names.includes(section)) return;
    if (typeof window.redHeimdallrActionsShowSection === 'function') {
        window.redHeimdallrActionsShowSection(section);
        return;
    }
    names.forEach(name => {
        document.getElementById(`red-heimdallr-section-${name}`)?.classList.toggle('hidden', name !== section);
        const tab = document.getElementById(`red-heimdallr-tab-${name}`);
        if (tab) {
            tab.setAttribute('aria-selected', String(name === section));
            tab.className = name === section
                ? 'px-3 py-2 rounded-lg bg-sky-600 text-white font-semibold transition-colors'
                : 'px-3 py-2 rounded-lg bg-slate-700 text-gray-200 hover:bg-slate-600 transition-colors';
        }
    });
    if (section === 'intel' && !_redHeimdallrIntelLoaded) redHeimdallrLoadIntel(false);
}

function redHeimdallrLoadIntel(force) {
    const list = document.getElementById('red-heimdallr-intel-list');
    const stamp = document.getElementById('red-heimdallr-intel-updated');
    if (!list) return;
    if (force || !_redHeimdallrIntelLoaded) list.innerHTML = '<div class="text-sm text-gray-400 p-2">Loading published Target Intel…</div>';
    fetch('/api/ulfberht/heimdallr/target-intel', {cache: 'no-store'})
        .then(response => { if (!response.ok) throw new Error('Target Intel is unavailable (' + response.status + ').'); return response.json(); })
        .then(data => {
            _redHeimdallrIntelLoaded = true;
            _redHeimdallrIntelAvailable = !!(data && data.available && Array.isArray(data.targets));
            _redHeimdallrIntel = _redHeimdallrIntelAvailable ? data.targets : [];
            _redHeimdallrTransitions = data && data.transition_watch || {available: false, transitions: []};
            redHeimdallrRenderTransitions();
            const database = data && data.manufacturer_database;
            const vendorNote = database && database.available ? ` · IEEE vendor list ${database.generated}` : '';
            if (stamp) stamp.textContent = data && data.available && data.generated_at
                ? `Report generated ${new Date(data.generated_at * 1000).toLocaleString()} · ${data.target_count} radios${vendorNote}`
                : `No published report${vendorNote}`;
            if (!_redHeimdallrIntel.some(row => row.bssid === _redHeimdallrIntelSelected)) _redHeimdallrIntelSelected = '';
            redHeimdallrRenderIntelList();
            redHeimdallrRenderIntelDetail();
        })
        .catch(error => { _redHeimdallrIntelLoaded = false; list.innerHTML = `<div class="text-sm text-amber-300 p-2">${escapeHtml(error.message || 'Could not load Target Intel.')}</div>`; });
}

function redHeimdallrRenderTransitions() {
    const status = document.getElementById('red-heimdallr-transition-status');
    const list = document.getElementById('red-heimdallr-transition-list');
    if (!status || !list) return;
    if (!_redHeimdallrTransitions.available) {
        status.textContent = _redHeimdallrTransitions.reason || 'Timeline history is unavailable.';
        list.innerHTML = '';
        return;
    }
    const query = (document.getElementById('red-heimdallr-transition-search')?.value || '').trim().toLocaleLowerCase();
    const windowValue = document.getElementById('red-heimdallr-transition-time')?.value || '7d';
    const maxAge = windowValue === '24h' ? 86400 : 7 * 86400;
    const now = Date.now() / 1000;
    const events = (_redHeimdallrTransitions.transitions || []).filter(event => {
        if (now - Number(event.ts) > maxAge) return false;
        return !query || [event.client, event.client_name, event.bssid, event.from_bssid, event.ssid]
            .some(value => String(value || '').toLocaleLowerCase().includes(query));
    });
    status.textContent = `${events.length} of ${Number(_redHeimdallrTransitions.event_count || 0)} timeline events · ${windowValue === '24h' ? 'previous 24 hours' : 'previous 7 days'}`;
    if (!events.length) {
        list.innerHTML = '<li class="text-xs text-gray-500 py-3">No matching transition events were recorded. Channel hopping can leave gaps in the observed history.</li>';
        return;
    }
    const labels = {roam: 'Roam observed', join: 'AP join observed', kicked: 'Disconnect by AP observed', left: 'Client disconnect observed'};
    list.innerHTML = events.map(event => {
        const date = Number.isFinite(Number(event.ts)) ? new Date(Number(event.ts) * 1000).toLocaleString() : 'time unknown';
        const client = event.client_name || event.client || 'Client identity unavailable';
        const move = event.from_bssid ? `${event.from_bssid} → ${event.bssid}` : event.bssid;
        const extra = [event.ssid, event.channel != null ? `ch ${event.channel}` : '', event.rssi != null ? `${event.rssi} dBm` : '']
            .filter(Boolean).join(' · ');
        return `<li class="py-3 text-xs"><div class="flex flex-wrap justify-between gap-x-4 gap-y-1"><span class="font-semibold text-gray-200">${escapeHtml(labels[event.kind] || 'Passive event')} · ${escapeHtml(client)}</span><time class="text-gray-500">${escapeHtml(date)}</time></div><div class="font-mono text-gray-300 mt-1">${escapeHtml(move)}</div>${extra ? `<div class="text-gray-500 mt-1">${escapeHtml(extra)}</div>` : ''}${event.why ? `<div class="text-gray-400 mt-1">${escapeHtml(event.why)}</div>` : ''}</li>`;
    }).join('');
}

function _redHeimdallrIntelFilterValues() {
    const value = id => {
        const control = document.getElementById(id);
        return control ? control.value : '';
    };
    return {
        query: value('red-heimdallr-intel-search').trim().toLocaleLowerCase(),
        time: value('red-heimdallr-intel-time') || 'all',
        outcome: value('red-heimdallr-intel-outcome'),
        band: value('red-heimdallr-intel-band'),
        security: value('red-heimdallr-intel-security'),
        pmf: value('red-heimdallr-intel-pmf'),
        scope: value('red-heimdallr-intel-scope') || 'all',
        sort: value('red-heimdallr-intel-sort') || 'newest'
    };
}

function _redHeimdallrIntelViewMessage(message) {
    const box = document.getElementById('red-heimdallr-intel-view-message');
    if (box) box.textContent = message || '';
}

function _redHeimdallrPersistIntelViews() {
    try {
        window.localStorage.setItem(_redHeimdallrIntelViewsKey, JSON.stringify(_redHeimdallrIntelViews));
        return true;
    } catch (error) {
        _redHeimdallrIntelViewMessage('Saved views could not be stored in this browser.');
        return false;
    }
}

function _redHeimdallrRenderIntelViews() {
    const select = document.getElementById('red-heimdallr-intel-view-select');
    if (!select) return;
    const current = select.value;
    select.innerHTML = '<option value="">Saved views…</option>' + _redHeimdallrIntelViews.map(view =>
        `<option value="${escapeHtml(view.id)}">${escapeHtml(view.name)}</option>`).join('');
    select.value = _redHeimdallrIntelViews.some(view => view.id === current) ? current : '';
    const remove = document.getElementById('red-heimdallr-intel-view-delete');
    if (remove) remove.disabled = !select.value;
}

function _redHeimdallrLoadIntelViews() {
    if (_redHeimdallrIntelViewsLoaded) return;
    _redHeimdallrIntelViewsLoaded = true;
    try {
        const raw = window.localStorage.getItem(_redHeimdallrIntelViewsKey);
        const parsed = raw ? JSON.parse(raw) : [];
        _redHeimdallrIntelViews = Array.isArray(parsed) ? parsed.filter(view => view &&
            typeof view.id === 'string' && typeof view.name === 'string' && view.filters &&
            typeof view.filters.query === 'string' && typeof view.filters.time === 'string' &&
            typeof view.filters.outcome === 'string' && typeof view.filters.band === 'string' &&
            typeof view.filters.security === 'string' && typeof view.filters.pmf === 'string' &&
            typeof view.filters.scope === 'string' && typeof view.filters.sort === 'string').slice(0, 30) : [];
    } catch (error) {
        _redHeimdallrIntelViews = [];
        _redHeimdallrIntelViewMessage('Saved views are unavailable in this browser.');
    }
    _redHeimdallrRenderIntelViews();
}

function redHeimdallrSaveIntelView() {
    _redHeimdallrLoadIntelViews();
    const nameControl = document.getElementById('red-heimdallr-intel-view-name');
    const name = nameControl ? nameControl.value.trim() : '';
    if (!name) {
        _redHeimdallrIntelViewMessage('Enter a name for this saved view.');
        if (nameControl) nameControl.focus();
        return;
    }
    const existing = _redHeimdallrIntelViews.find(view => view.name.toLocaleLowerCase() === name.toLocaleLowerCase());
    if (!existing && _redHeimdallrIntelViews.length >= 30) {
        _redHeimdallrIntelViewMessage('This browser already has 30 saved views. Delete one before adding another.');
        return;
    }
    const view = {id: existing ? existing.id : 'view-' + Date.now(), name, filters: _redHeimdallrIntelFilterValues()};
    if (existing) _redHeimdallrIntelViews = _redHeimdallrIntelViews.map(item => item.id === existing.id ? view : item);
    else _redHeimdallrIntelViews.push(view);
    if (!_redHeimdallrPersistIntelViews()) return;
    _redHeimdallrRenderIntelViews();
    const select = document.getElementById('red-heimdallr-intel-view-select');
    if (select) {
        select.value = view.id;
        const remove = document.getElementById('red-heimdallr-intel-view-delete');
        if (remove) remove.disabled = false;
    }
    _redHeimdallrIntelViewMessage(existing ? 'Saved view updated.' : 'Saved view added on this browser.');
}

function redHeimdallrLoadIntelView(id) {
    _redHeimdallrLoadIntelViews();
    const view = _redHeimdallrIntelViews.find(item => item.id === id);
    if (!view) return;
    const values = {
        'red-heimdallr-intel-search': view.filters.query,
        'red-heimdallr-intel-time': view.filters.time,
        'red-heimdallr-intel-outcome': view.filters.outcome,
        'red-heimdallr-intel-band': view.filters.band,
        'red-heimdallr-intel-security': view.filters.security,
        'red-heimdallr-intel-pmf': view.filters.pmf,
        'red-heimdallr-intel-scope': view.filters.scope,
        'red-heimdallr-intel-sort': view.filters.sort
    };
    Object.keys(values).forEach(id => {
        const control = document.getElementById(id);
        if (control) control.value = values[id];
    });
    _redHeimdallrIntelViewMessage('Saved view loaded. The selected radio and action scope were not changed.');
    redHeimdallrRenderIntelList();
}

function redHeimdallrDeleteIntelView() {
    _redHeimdallrLoadIntelViews();
    const select = document.getElementById('red-heimdallr-intel-view-select');
    const id = select ? select.value : '';
    if (!id) return;
    _redHeimdallrIntelViews = _redHeimdallrIntelViews.filter(view => view.id !== id);
    if (!_redHeimdallrPersistIntelViews()) return;
    _redHeimdallrRenderIntelViews();
    _redHeimdallrIntelViewMessage('Saved view deleted. Current filters remain in place.');
}

function _redHeimdallrSyncIntelOptions(id, values, label) {
    const select = document.getElementById(id);
    if (!select) return;
    const selected = select.value;
    const normalized = Array.from(new Set(values.map(value => String(value || 'unknown').trim() || 'unknown')))
        .sort((a, b) => a.localeCompare(b));
    if (selected && !normalized.some(value => value.toLocaleLowerCase() === selected.toLocaleLowerCase())) normalized.unshift(selected);
    select.innerHTML = `<option value="">All ${label}</option>` + normalized.map(value =>
        `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join('');
    select.value = selected;
}

function _redHeimdallrSyncIntelFilterOptions() {
    const security = [];
    const pmf = [];
    const outcomes = [];
    _redHeimdallrIntel.forEach(row => {
        security.push(row.security || 'unknown');
        pmf.push(row.pmf || 'unknown');
        Object.keys(row.outcomes || {}).forEach(value => outcomes.push(value));
        (row.engagements || []).forEach(run => outcomes.push(run.verdict || 'unknown'));
    });
    _redHeimdallrSyncIntelOptions('red-heimdallr-intel-security', security, 'security');
    _redHeimdallrSyncIntelOptions('red-heimdallr-intel-pmf', pmf, 'PMF');
    _redHeimdallrSyncIntelOptions('red-heimdallr-intel-outcome', outcomes, 'outcomes');
}

function _redHeimdallrRunMatchesIntelFilters(runs, filters, now) {
    const runFiltersActive = filters.time !== 'all' || !!filters.outcome || filters.scope !== 'all';
    if (!runFiltersActive) return true;
    return runs.some(run => {
        if (filters.outcome && String(run.verdict || 'unknown').toLocaleLowerCase() !== filters.outcome.toLocaleLowerCase()) return false;
        if (filters.scope === 'client' && run.broadcast) return false;
        if (filters.scope === 'broadcast' && !run.broadcast) return false;
        if (filters.time !== 'all') {
            const timestamp = Number(run.ts);
            if (!Number.isFinite(timestamp) || timestamp <= 0) return false;
            const age = Math.max(0, now - timestamp);
            if (filters.time === '7d' && age > 7 * 86400) return false;
            if (filters.time === '30d' && age > 30 * 86400) return false;
            if (filters.time === '90d' && age > 90 * 86400) return false;
            if (filters.time === 'older90d' && age <= 90 * 86400) return false;
        }
        return true;
    });
}

function redHeimdallrClearIntelFilters() {
    ['red-heimdallr-intel-search', 'red-heimdallr-intel-outcome', 'red-heimdallr-intel-band',
        'red-heimdallr-intel-security', 'red-heimdallr-intel-pmf'].forEach(id => {
        const control = document.getElementById(id);
        if (control) control.value = '';
    });
    const defaults = {
        'red-heimdallr-intel-time': 'all',
        'red-heimdallr-intel-scope': 'all',
        'red-heimdallr-intel-sort': 'newest'
    };
    Object.keys(defaults).forEach(id => {
        const control = document.getElementById(id);
        if (control) control.value = defaults[id];
    });
    const advanced = document.getElementById('red-heimdallr-intel-advanced');
    if (advanced) advanced.open = false;
    const saved = document.getElementById('red-heimdallr-intel-view-select');
    if (saved) saved.value = '';
    _redHeimdallrIntelViewMessage('Filters cleared. The selected radio and action scope were not changed.');
    redHeimdallrRenderIntelList();
}

function redHeimdallrRenderIntelList() {
    _redHeimdallrLoadIntelViews();
    const box = document.getElementById('red-heimdallr-intel-list');
    if (!box) return;
    if (!_redHeimdallrIntelLoaded) {
        box.innerHTML = '<div class="text-sm text-gray-400 p-2">No published report yet. From Ulfbehrt, run <code>sudo python3 -m heimdallr_ops report --publish</code>.</div>';
        return;
    }
    if (!_redHeimdallrIntelAvailable) {
        box.innerHTML = '<div class="text-sm text-gray-400 p-2">No published report yet. From Ulfbehrt, run <code>sudo python3 -m heimdallr_ops report --publish</code>.</div>';
        return;
    }
    _redHeimdallrSyncIntelFilterOptions();
    const filters = _redHeimdallrIntelFilterValues();
    const now = Date.now() / 1000;
    const matches = _redHeimdallrIntel.filter(row => {
        const runs = Array.isArray(row.engagements) ? row.engagements : [];
        const searchValues = [row.ssid, row.bssid, row.manufacturer, ...(row.client_history || []).map(client => client.mac),
            ...runs.flatMap(run => [run.id, run.verdict, run.client, run.mode])];
        if (filters.query && !searchValues.some(value => String(value || '').toLocaleLowerCase().includes(filters.query))) return false;
        if (filters.band && _redHeimdallrBand(row.channel) !== filters.band) return false;
        if (filters.security && String(row.security || 'unknown').toLocaleLowerCase() !== filters.security.toLocaleLowerCase()) return false;
        if (filters.pmf && String(row.pmf || 'unknown').toLocaleLowerCase() !== filters.pmf.toLocaleLowerCase()) return false;
        return _redHeimdallrRunMatchesIntelFilters(runs, filters, now);
    });
    const rows = matches.slice().sort((a, b) => {
        if (filters.sort === 'runs') return Number(b.engagement_count || 0) - Number(a.engagement_count || 0)
            || String(a.ssid || '').localeCompare(String(b.ssid || ''));
        if (filters.sort === 'ssid') return String(a.ssid || '').localeCompare(String(b.ssid || ''));
        if (filters.sort === 'observed') return (a.last_observed_age_seconds ?? Number.MAX_SAFE_INTEGER)
            - (b.last_observed_age_seconds ?? Number.MAX_SAFE_INTEGER);
        return Number(b.last_engagement_ts || 0) - Number(a.last_engagement_ts || 0)
            || String(a.ssid || '').localeCompare(String(b.ssid || ''));
    });
    const count = document.getElementById('red-heimdallr-intel-count');
    if (count) count.textContent = `Showing ${rows.length} of ${_redHeimdallrIntel.length} radios`;
    const selectedMessage = document.getElementById('red-heimdallr-intel-selected-message');
    if (selectedMessage) {
        const selectedHidden = !!_redHeimdallrIntelSelected && !rows.some(row => row.bssid === _redHeimdallrIntelSelected);
        selectedMessage.classList.toggle('hidden', !selectedHidden);
        selectedMessage.textContent = selectedHidden ? 'The selected radio is outside these filters; its history remains open.' : '';
    }
    box.innerHTML = rows.length ? rows.map(row => {
        const selected = row.bssid === _redHeimdallrIntelSelected;
        return `<button type="button" onclick="redHeimdallrSelectIntel('${escapeHtml(row.bssid)}')" class="w-full text-left rounded-lg border px-3 py-3 ${selected ? 'border-blue-500 bg-blue-950/40' : 'border-slate-700 hover:bg-slate-800/70'}">
            <span class="block font-semibold">${escapeHtml(row.ssid || '(not observed)')}</span>
            <span class="block text-xs text-gray-400 font-mono mt-1">${escapeHtml(row.bssid)} · ${escapeHtml(_redHeimdallrBand(row.channel))} ch ${escapeHtml(String(row.channel ?? '?'))}</span>
            <span class="block text-xs text-gray-400 mt-1">${escapeHtml(_redHeimdallrManufacturer(row))}</span>
            <span class="block text-xs text-gray-500 mt-1">${Number(row.engagement_count || 0)} saved runs · AP last heard ${escapeHtml(_redHeimdallrAge(row.last_observed_age_seconds))}</span>
        </button>`;
    }).join('') : '<div class="text-sm text-gray-400 p-2">No radios match these filters. <button type="button" onclick="redHeimdallrClearIntelFilters()" class="underline text-sky-300">Clear filters</button></div>';
}

function redHeimdallrSelectIntel(bssid) {
    _redHeimdallrIntelSelected = bssid;
    _redHeimdallrIntelRunFocus = '';
    redHeimdallrRenderIntelList();
    redHeimdallrRenderIntelDetail();
}

function redHeimdallrOpenIntelRun(bssid, engagementId) {
    if (typeof bssid !== 'string' || !bssid || typeof engagementId !== 'string' || !engagementId) return;
    _redHeimdallrIntelSelected = bssid;
    _redHeimdallrIntelRunFocus = engagementId;
    redHeimdallrShowSection('intel');
    if (_redHeimdallrIntelLoaded) {
        redHeimdallrRenderIntelList();
        redHeimdallrRenderIntelDetail();
    }
}

function redHeimdallrOpenIntelRadio(bssid) {
    if (typeof bssid !== 'string' || !/^([0-9a-f]{2}:){5}[0-9a-f]{2}$/i.test(bssid)) return;
    _redHeimdallrIntelSelected = bssid.toLowerCase();
    _redHeimdallrIntelRunFocus = '';
    if (typeof showTab === 'function') showTab('mesh');
    if (typeof showMeshView === 'function') showMeshView('heimdallr');
    redHeimdallrShowSection('intel');
    if (_redHeimdallrIntelLoaded) {
        redHeimdallrRenderIntelList();
        redHeimdallrRenderIntelDetail();
    }
}
window.redHeimdallrOpenIntelRadio = redHeimdallrOpenIntelRadio;

function redHeimdallrRenderIntelDetail() {
    const box = document.getElementById('red-heimdallr-intel-detail');
    if (!box) return;
    const target = _redHeimdallrIntel.find(row => row.bssid === _redHeimdallrIntelSelected);
    if (!target) { box.innerHTML = '<div class="text-sm text-gray-400">Choose a radio to review its observed history.</div>'; return; }
    const outcomes = Object.entries(target.outcomes || {}).map(([name, count]) => `${escapeHtml(name)} ${Number(count)}`).join(' · ') || 'no saved runs';
    const siblings = (target.same_ssid_radios_observed || []).filter(row => row.bssid !== target.bssid);
    const clients = target.client_history || [];
    const runs = target.engagements || [];
    const age = _redHeimdallrAge(target.last_observed_age_seconds);
    const runRows = runs.slice().reverse().map(run => {
        const extra = run.radio_transition_observed?.length ? 'client transition observed' : (run.client_events?.length ? 'client join/roam observed' : 'no client join/roam event recorded');
        const focused = run.id === _redHeimdallrIntelRunFocus;
        const timestamp = typeof run.ts === 'number' && Number.isFinite(run.ts) ? new Date(run.ts * 1000).toLocaleString() : 'time unknown';
        return `<li data-red-heimdallr-run="${escapeHtml(run.id || '')}" class="py-2 border-b border-slate-800 ${focused ? 'rounded border border-sky-500 bg-sky-950/30 px-2' : ''}"><b>${escapeHtml(run.id || 'run')}</b> · ${escapeHtml(run.verdict || 'unknown')} · ${escapeHtml(run.broadcast ? 'broadcast client' : (run.client || 'client unknown'))}<div class="text-gray-500 mt-1">${escapeHtml(timestamp)} · ${escapeHtml(_redHeimdallrAge(Math.max(0, (Date.now()/1000) - (run.ts || 0))))}</div><div class="text-gray-500 mt-1">${Number(run.true_count || 0)} observed frames · ${Number(run.harvests || 0)} harvests · ${escapeHtml(extra)}</div></li>`;
    }).join('');
    box.innerHTML = `<div class="flex flex-wrap items-start justify-between gap-3"><div><h4 class="text-lg font-semibold">${escapeHtml(target.ssid || '(not observed)')}</h4><div class="font-mono text-xs text-gray-400 mt-1">${escapeHtml(target.bssid)}</div><div class="text-xs text-gray-400 mt-1">${escapeHtml(_redHeimdallrManufacturer(target))}</div></div><div class="flex flex-wrap gap-2"><button onclick="redHeimdallrPrintIntelReport()" class="bg-slate-700 hover:bg-slate-600 text-white px-3 py-2 rounded-lg text-xs">Print report</button><button onclick="redHeimdallrUseIntelInRecon('${escapeHtml(target.bssid)}')" class="bg-Ragnar-600 hover:bg-Ragnar-700 text-white px-3 py-2 rounded-lg text-xs">Use this radio in Recon</button></div></div>
        <div class="grid sm:grid-cols-2 xl:grid-cols-4 gap-2 mt-4">
          <div class="bg-slate-900/60 rounded p-3 text-xs"><span class="text-gray-500">Radio</span><div class="mt-1">${escapeHtml(_redHeimdallrBand(target.channel))} ch ${escapeHtml(String(target.channel ?? '?'))}</div></div>
          <div class="bg-slate-900/60 rounded p-3 text-xs"><span class="text-gray-500">Security / PMF</span><div class="mt-1">${escapeHtml(target.security || 'unknown')} / ${escapeHtml(target.pmf || 'unknown')}</div></div>
          <div class="bg-slate-900/60 rounded p-3 text-xs"><span class="text-gray-500">AP last observed</span><div class="mt-1">${escapeHtml(age)}</div></div>
          <div class="bg-slate-900/60 rounded p-3 text-xs"><span class="text-gray-500">Saved outcomes</span><div class="mt-1">${outcomes}</div></div>
        </div>
        <p class="text-xs text-gray-400 mt-3">Reaction observed in saved history: ${target.reaction_observed === null ? 'no runs to assess' : target.reaction_observed ? 'yes' : 'no'}. Past outcomes are observations, not guarantees.</p>
        <div class="grid md:grid-cols-2 gap-4 mt-4"><section><h5 class="font-semibold text-sm">Client history <span class="text-gray-500 font-normal">(${clients.length})</span></h5><ul class="text-xs text-gray-300 mt-2 space-y-1">${clients.length ? clients.map(client => `<li class="py-2 border-b border-slate-800"><span class="font-semibold">${escapeHtml(client.display_name || client.mac)}</span>${client.display_name ? ` <span class="font-mono text-gray-500">(${escapeHtml(client.mac)})</span>` : ''} · last seen ${escapeHtml(_redHeimdallrAge(client.last_observed_age_seconds))} · ${Number(client.engagement_count || 0)} directed runs · ${Number(client.harvests || 0)} harvests</li>`).join('') : '<li class="text-gray-500 py-2">No client history in this report.</li>'}</ul></section>
        <section><h5 class="font-semibold text-sm">Other radios observed with this SSID <span class="text-gray-500 font-normal">(${siblings.length})</span></h5><ul class="text-xs text-gray-300 mt-2 space-y-1">${siblings.length ? siblings.map(radio => `<li class="py-2 border-b border-slate-800 font-mono">${escapeHtml(radio.bssid)} · ch ${escapeHtml(String(radio.channel ?? '?'))} · PMF ${escapeHtml(radio.pmf || 'unknown')} · ${Number(radio.engagement_count || 0)} runs</li>`).join('') : '<li class="text-gray-500 py-2">No sibling radios recorded.</li>'}</ul><h5 class="font-semibold text-sm mt-4">Broadcast history</h5><p class="text-xs text-gray-400 mt-2">${Number(target.broadcast_history?.engagement_count || 0)} runs · ${escapeHtml(Object.entries(target.broadcast_history?.outcomes || {}).map(([name, count]) => `${escapeHtml(name)} ${Number(count)}`).join(' · ') || 'no saved runs')}</p><h5 class="font-semibold text-sm mt-4">Recent runs</h5><ul class="text-xs text-gray-300 mt-2">${runRows || '<li class="text-gray-500 py-2">No saved runs for this radio.</li>'}</ul></section></div>`;
    if (_redHeimdallrIntelRunFocus) {
        const focusedRun = Array.from(box.querySelectorAll('[data-red-heimdallr-run]'))
            .find(row => row.dataset.redHeimdallrRun === _redHeimdallrIntelRunFocus);
        if (focusedRun) focusedRun.scrollIntoView({behavior: 'smooth', block: 'center'});
    }
}

function redHeimdallrPrintIntelReport() {
    const target = _redHeimdallrIntel.find(row => row.bssid === _redHeimdallrIntelSelected);
    if (!target) return;
    const printWindow = window.open('', '_blank');
    if (!printWindow) {
        window.alert('The report window was blocked. Allow pop-ups for Ragnar, then try again.');
        return;
    }
    const esc = value => escapeHtml(String(value == null ? '' : value));
    const labels = {radio: new Map(), client: new Map()};
    const addressLabel = (value, kind) => {
        const text = String(value || '').trim().toLowerCase();
        if (!/^([0-9a-f]{2}:){5}[0-9a-f]{2}$/.test(text)) return kind === 'radio' ? 'Radio identity unavailable' : 'Device identity unavailable';
        const map = labels[kind];
        if (!map.has(text)) map.set(text, `${kind === 'radio' ? 'Radio' : 'Client'} ${String(map.size + 1).padStart(3, '0')}`);
        return map.get(text);
    };
    const clients = target.client_history || [];
    const siblings = (target.same_ssid_radios_observed || []).filter(row => row.bssid !== target.bssid);
    const runs = (target.engagements || []).slice().reverse();
    const outcomes = Object.entries(target.outcomes || {}).map(([name, count]) => `${name}: ${Number(count)}`).join(' · ') || 'No saved runs';
    const created = new Date().toLocaleString();
    const variants = {};
    for (const includeNames of [false, true]) for (const includeSsids of [false, true]) {
        const networkName = includeSsids ? (target.ssid || '(not observed)') : 'Network name hidden';
        const clientRows = clients.length ? clients.map(client => {
            const label = addressLabel(client.mac, 'client');
            return `<tr><td>${esc(includeNames && client.display_name ? client.display_name : label)}</td><td>${esc(label)}</td><td>${esc(_redHeimdallrAge(client.last_observed_age_seconds))}</td><td>${Number(client.engagement_count || 0)}</td><td>${Number(client.harvests || 0)}</td></tr>`;
        }).join('') : '<tr><td colspan="5">No client history recorded.</td></tr>';
            const siblingRows = siblings.length ? siblings.map(radio => `<tr><td>${esc(addressLabel(radio.bssid, 'radio'))}</td><td>${esc(includeSsids ? (radio.ssid || networkName) : 'Network name hidden')}</td><td>${esc(String(radio.channel != null ? radio.channel : '?'))}</td><td>${esc(radio.pmf || 'unknown')}</td><td>${Number(radio.engagement_count || 0)}</td></tr>`).join('') : '<tr><td colspan="5">No sibling radios recorded.</td></tr>';
        const runRows = runs.length ? runs.map(run => {
            const timestamp = typeof run.ts === 'number' && Number.isFinite(run.ts) ? new Date(run.ts * 1000).toLocaleString() : 'time unknown';
            const rawClient = run.client || '';
            const client = run.broadcast ? 'Broadcast client' : addressLabel(rawClient, 'client');
            const matchingClient = clients.find(item => String(item.mac || '').toLowerCase() === String(rawClient).toLowerCase());
            const clientText = includeNames && matchingClient && matchingClient.display_name ? `${matchingClient.display_name} (${client})` : client;
            const evidence = run.radio_transition_observed && run.radio_transition_observed.length ? 'Client transition observed' : (run.client_events && run.client_events.length ? 'Client join/roam observed' : 'No client join/roam event recorded');
            return `<tr><td>${esc(run.id || 'run')}</td><td>${esc(timestamp)}</td><td>${esc(run.verdict || 'unknown')}</td><td>${esc(clientText)}</td><td>${Number(run.true_count || 0)}</td><td>${Number(run.harvests || 0)}</td><td>${esc(evidence)}</td></tr>`;
        }).join('') : '<tr><td colspan="7">No engagement runs recorded.</td></tr>';
        const key = `${includeNames ? 1 : 0}${includeSsids ? 1 : 0}`;
        variants[key] = `<h1>Heimdallr target report</h1><p class="meta">Generated ${esc(created)} · Passive and historical observations</p><h2>Target radio</h2><table><tbody><tr><th>SSID</th><td>${esc(networkName)}</td></tr><tr><th>Radio</th><td>${esc(addressLabel(target.bssid, 'radio'))}</td></tr><tr><th>Band / channel</th><td>${esc(_redHeimdallrBand(target.channel))} / ${esc(String(target.channel != null ? target.channel : '?'))}</td></tr><tr><th>Security / PMF</th><td>${esc(target.security || 'unknown')} / ${esc(target.pmf || 'unknown')}</td></tr><tr><th>Last observed</th><td>${esc(_redHeimdallrAge(target.last_observed_age_seconds))}</td></tr><tr><th>Saved outcomes</th><td>${esc(outcomes)}</td></tr><tr><th>Client reaction observed</th><td>${target.reaction_observed === null ? 'No runs to assess' : target.reaction_observed ? 'Yes' : 'No'}</td></tr></tbody></table><h2>Client history</h2><table><thead><tr><th>Device name</th><th>Client label</th><th>Last seen</th><th>Directed runs</th><th>Harvests</th></tr></thead><tbody>${clientRows}</tbody></table><h2>Other radios observed with this network</h2><table><thead><tr><th>Radio label</th><th>SSID</th><th>Channel</th><th>PMF</th><th>Saved runs</th></tr></thead><tbody>${siblingRows}</tbody></table><h2>Engagement history</h2><table><thead><tr><th>Run</th><th>Time</th><th>Observed outcome</th><th>Client</th><th>Frames</th><th>Harvests</th><th>Client evidence</th></tr></thead><tbody>${runRows}</tbody></table><p class="notice">Addresses are pseudonymized consistently within this report. Network names and device names follow the selections above. These records describe passive observations and past engagement outcomes; they do not confirm current association or predict future results.</p><p class="muted">This preview is generated locally in this browser. Use Print / Save as PDF when ready; no report is saved to Ragnar automatically.</p>`;
    }
    const serializedVariants = JSON.stringify(variants).replace(/</g, '\\u003c');
    printWindow.document.open();
    printWindow.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>Heimdallr target report</title><style>
      @page{size:landscape;margin:12mm}body{font:14px/1.45 Arial,sans-serif;color:#172033;margin:32px;background:#f2f4f8}.toolbar{position:sticky;top:0;background:#fff;border:1px solid #cbd1dc;padding:14px;margin:-16px -16px 22px;box-shadow:0 2px 8px #0002}.toolbar label{margin-right:20px}.toolbar button{padding:8px 14px;margin-right:8px}#report{background:#fff;padding:24px;border:1px solid #d5d9e0}h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:24px 0 8px}p,.muted{color:#586174}.meta{margin:0 0 20px}table{border-collapse:collapse;width:100%;margin:8px 0 18px;page-break-inside:auto}th,td{border:1px solid #cbd1dc;padding:7px;text-align:left;vertical-align:top}th{background:#edf0f5}tr{page-break-inside:avoid}.notice{border:1px solid #aeb8c8;padding:10px;margin:16px 0}@media print{body{margin:0;background:#fff}.toolbar{display:none}#report{border:0;padding:0}h2{break-after:avoid}}
      </style></head><body><div class="toolbar"><strong>Review privacy choices</strong><p class="muted">Addresses use consistent report-local labels. Names and SSIDs are hidden unless included below.</p><label><input id="include-names" type="checkbox"> Include device names</label><label><input id="include-ssids" type="checkbox"> Include SSIDs</label><button id="print-report" type="button">Print / Save as PDF</button><button type="button" onclick="window.close()">Close</button></div><main id="report"></main><script>const variants=${serializedVariants};const names=document.getElementById('include-names');const ssids=document.getElementById('include-ssids');const report=document.getElementById('report');function updatePreview(){report.innerHTML=variants[(names.checked?'1':'0')+(ssids.checked?'1':'0')];}names.addEventListener('change',updatePreview);ssids.addEventListener('change',updatePreview);document.getElementById('print-report').addEventListener('click',()=>window.print());updatePreview();</script></body></html>`);
    printWindow.document.close();
}

function redHeimdallrUseIntelInRecon(bssid) {
    const ap = _redHeimdallrSelection.aps.find(row => row.bssid === bssid);
    if (!ap) {
        redHeimdallrShowSection('recon');
        const message = document.getElementById('red-heimdallr-handoff-msg');
        if (message) message.textContent = 'This radio is in report history but is not in the current passive AP snapshot. Refresh sensor inventory before selecting it.';
        return;
    }
    redHeimdallrShowSection('recon');
    redHeimdallrChooseAp(bssid);
}

document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('red-heimdallr-transition-search')?.addEventListener('input', redHeimdallrRenderTransitions);
    document.getElementById('red-heimdallr-transition-time')?.addEventListener('change', redHeimdallrRenderTransitions);
    const bssid = new URLSearchParams(window.location.search).get('heimdallr_bssid');
    if (!bssid) return;
    redHeimdallrOpenIntelRadio(bssid);
    const url = new URL(window.location.href);
    url.searchParams.delete('heimdallr_bssid');
    window.history.replaceState({}, '', url.pathname + url.search + url.hash);
});
