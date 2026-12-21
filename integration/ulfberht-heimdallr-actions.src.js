// Heimdallr Actions + Arsenal-backed sequence authoring for Ulfberht.
// Loaded after heimdallr_ulfberht.js and ragnar_modern.js.
(() => {
    let loaded = false;
    let edition = {};
    let playbookData = {};
    let selectedTools = new Set();
    let selectedActions = new Set();
    let steps = [];
    let chosenPlaybook = '';
    let actionInterfacesLoaded = false;
    let ragnarPollRequest = null;
    let softwarePollRequest = null;
    let settingsLoad = null;
    let releaseCheckRunning = false;
    let softwareReviewBusy = false;
    let ragnarReviewBusy = false;

    function syncReviewButtons() {
        for (const [kind, busy] of [['software', softwareReviewBusy], ['ragnar', ragnarReviewBusy]]) {
            const button = $('red-heimdallr-settings-' + kind + '-install');
            const progress = $('red-heimdallr-settings-' + kind + '-progress');
            if (button) button.disabled = Boolean(settingsLoad || releaseCheckRunning || busy || progress?.dataset.running);
        }
    }

    const $ = id => document.getElementById(id);
    const uiLabel = value => String(value ?? '').replace(/\bRed\b/g, 'Ulfbehrt')
        .replace(/\bUlfbehrt patch\b/gi, 'Heimdallr patch');
    const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
    const ageText = seconds => {
        if (!Number.isFinite(seconds)) return 'unknown';
        if (seconds < 60) return `${Math.floor(seconds)}s ago`;
        if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
        if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
        return `${Math.floor(seconds / 86400)}d ago`;
    };

    function currentSelection() {
        try {
            const ap = _redHeimdallrSelection.aps.find(row => row.bssid === _redHeimdallrSelection.bssid);
            return {
                ap: ap || null,
                client: _redHeimdallrSelection.client || '',
                broadcast: !!_redHeimdallrSelection.broadcast,
                siblings: !!_redHeimdallrSelection.siblings,
                related: typeof _redHeimdallrScopedAps === 'function' ? _redHeimdallrScopedAps() : []
            };
        } catch (_) {
            const pending = window._redHeimdallrPendingSelection || {};
            return {ap: pending.bssid ? pending : null, client: pending.client || '',
                broadcast: !!pending.broadcast, siblings: false, related: pending.related_radios || []};
        }
    }

    function setMessage(text, tone) {
        const node = $('red-heimdallr-actions-message');
        if (!node) return;
        node.textContent = text || '';
        node.className = `text-xs mt-3 ${tone === 'error' ? 'text-red-300' : tone === 'ok' ? 'text-emerald-300' : 'text-gray-400'}`;
    }

    function setRunStatus(text, tone = '') {
        const node = $('red-heimdallr-action-run-status');
        if (!node) return;
        node.textContent = text || '';
        node.className = `text-xs ${tone === 'error' ? 'text-red-300' : tone === 'ok' ? 'text-emerald-300' : 'text-gray-400'}`;
    }

    async function startFresh() {
        const button = $('red-heimdallr-start-fresh');
        const status = $('red-heimdallr-start-fresh-status');
        if (!button || !status || button.disabled) return;
        const accepted = window.confirm('Start Fresh will clear learned access-point and client observations, PMF readiness, the timeline, learned trust, and site-specific inventory mappings, then request a fresh sensor access-point table. Saved engagement reports, your trust choices, manual device names, and the enrichment opt-in will stay. Continue?');
        if (!accepted) return;
        button.disabled = true;
        status.textContent = 'Sending the Start Fresh request to Heimdallr…';
        try {
            const response = await fetch('/api/ulfberht/heimdallr/fresh-start', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({confirmed: true})
            });
            const started = await response.json();
            if (!response.ok || !started.ok || !Number.isFinite(Number(started.request_at))) {
                throw new Error(started.error || 'Start Fresh request did not start.');
            }
            const requestedAt = Number(started.request_at);
            status.textContent = 'Request accepted. Waiting for the Bridge to clear old observations and ask the sensor for its current access-point table…';
            const deadline = Date.now() + 60000;
            while (Date.now() < deadline) {
                await new Promise(resolve => setTimeout(resolve, 2000));
                const check = await fetch('/api/ulfberht/heimdallr/fresh-status', {cache: 'no-store'});
                const result = await check.json();
                const appliedAt = Number(result.last_fresh?.at);
                if (check.ok && result.ok && Number.isFinite(appliedAt) && appliedAt >= requestedAt) {
                    if (typeof loadRedHeimdallr === 'function') loadRedHeimdallr(true);
                    status.textContent = result.sensor_connected
                        ? 'Fresh start completed. Old site inventory mappings were cleared; the sensor table was requested.'
                        : 'Fresh start completed. Old site inventory mappings were cleared; Recon will repopulate when the sensor reconnects.';
                    return;
                }
            }
            status.textContent = 'The request was accepted, but the Bridge has not acknowledged it yet. Check that Heimdallr is running; Recon will refresh when new observations arrive.';
        } catch (error) {
            status.textContent = error.message || 'Could not start fresh.';
        } finally {
            button.disabled = false;
        }
    }

    function updateRunButton() {
        const button = $('red-heimdallr-action-run');
        const s = currentSelection();
        if (!button) return;
        const count = Number($('red-heimdallr-action-count')?.value);
        const dwell = Number($('red-heimdallr-action-dwell')?.value);
        button.disabled = !actionInterfacesLoaded || !s.ap || (!s.client && !s.broadcast) ||
            !Number.isInteger(count) || count < 1 || count > 128 || !Number.isFinite(dwell) || dwell < 5 || dwell > 180;
    }

    async function loadActionInterfaces() {
        const select = $('red-heimdallr-action-interface');
        if (!select) return;
        select.innerHTML = '<option value="">Loading interfaces…</option>';
        setRunStatus('Checking available wireless interfaces…');
        try {
            const response = await fetch('/api/ulfberht/heimdallr/action-interfaces', {cache: 'no-store'});
            const data = await response.json();
            if (!response.ok || !data.ok) throw new Error(data.error || 'Could not list wireless interfaces.');
            const rows = Array.isArray(data.interfaces) ? data.interfaces : [];
            if (!rows.length) throw new Error('No managed or monitor wireless interfaces were found.');
            select.innerHTML = rows.map(row => `<option value="${esc(row.name)}">${esc(row.name)} · ${esc(row.type)}${row.channel ? ` · ch ${esc(String(row.channel))}` : ''}</option>`).join('');
            actionInterfacesLoaded = true;
            setRunStatus('Interface list ready. The selected adapter will be restored after an automatic run.', 'ok');
        } catch (error) {
            actionInterfacesLoaded = false;
            select.innerHTML = '<option value="">Interface list unavailable</option>';
            setRunStatus(error.message || 'Could not list wireless interfaces.', 'error');
        }
        updateRunButton();
    }

    function actionRequest() {
        const s = currentSelection();
        if (!s.ap) throw new Error('Select a radio in Recon first.');
        if (!s.broadcast && !s.client) throw new Error('Select a client in Target Intel or explicitly choose broadcast.');
        const interfaceName = $('red-heimdallr-action-interface')?.value || '';
        const count = Number($('red-heimdallr-action-count')?.value);
        const dwell = Number($('red-heimdallr-action-dwell')?.value);
        if (!interfaceName) throw new Error('Select a wireless interface.');
        if (!Number.isInteger(count) || count < 1 || count > 128) throw new Error('Count must be a finite number from 1 to 128.');
        if (!Number.isFinite(dwell) || dwell < 5 || dwell > 180) throw new Error('Reconnect dwell must be 5 to 180 seconds.');
        return {bssid: s.ap.bssid, channel: Number(s.ap.channel), client: s.broadcast ? null : s.client,
            broadcast: !!s.broadcast, interface: interfaceName, count, dwell_s: dwell,
            reconnect_scan: !!$('red-heimdallr-action-sweep')?.checked};
    }

    async function runScopedAction() {
        const button = $('red-heimdallr-action-run');
        const resultBox = $('red-heimdallr-action-run-result');
        const historyButton = $('red-heimdallr-action-run-open-intel');
        try {
            const request = actionRequest();
            if (resultBox) { resultBox.classList.add('hidden'); resultBox.textContent = ''; }
            if (historyButton) historyButton.classList.add('hidden');
            setRunStatus('Preparing the exact-scope confirmation…');
            button.disabled = true;
            const previewResponse = await fetch('/api/ulfberht/heimdallr/action-preview', {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(request)
            });
            const preview = await previewResponse.json();
            if (!previewResponse.ok || !preview.ok) throw new Error(preview.error || 'Could not prepare the run confirmation.');
            const freshness = [
                `AP last heard: ${ageText(preview.ap_age_seconds)}`,
                request.broadcast ? '' : `Client last observed: ${preview.client_observation_found ? ageText(preview.client_age_seconds) : 'not found in the current passive inventory'}`,
                preview.freshness_warning ? 'Freshness warning: one or more records are older than 5 minutes.' : '',
                'Passive observation age does not confirm current client association.'
            ].filter(Boolean).join('\n');
            const extra = `\n\n${freshness}\n\nInterface: ${request.interface}\nCount: ${request.count}\nReconnect dwell: ${request.dwell_s}s`;
            if (!window.confirm(preview.confirmation + extra + '\n\nStart this scoped engagement?')) {
                setRunStatus('Cancelled. Nothing was fired.');
                return;
            }
            setRunStatus('Running: focusing the sensor, preparing the interface, firing, then assessing…');
            const runResponse = await fetch('/api/ulfberht/heimdallr/action-run', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({...request, engagement_id: preview.engagement_id, confirmed: true})
            });
            const run = await runResponse.json();
            if (!runResponse.ok || !run.ok) throw new Error(run.error || 'The scoped engagement did not complete.');
            const report = run.report || {};
            if (resultBox) {
                resultBox.textContent = [
                    `Engagement ${run.engagement_id}: ${report.verdict || 'unknown'}`,
                    `Target frames: ${report.target_deauths_live ?? report.true_count ?? 0} · harvests: ${report.harvests ?? 0}`,
                    `Record: ${run.record_path || 'not reported'}`,
                    run.target_intel_published ? `Target Intel refreshed: ${run.target_intel_published}` : '',
                    ...(run.events || []).slice(-6)
                ].filter(Boolean).join('\n');
                resultBox.classList.remove('hidden');
            }
            if (historyButton && run.target_intel_published && typeof redHeimdallrOpenIntelRun === 'function') {
                historyButton.onclick = () => redHeimdallrOpenIntelRun(request.bssid, run.engagement_id);
                historyButton.classList.remove('hidden');
            }
            if (run.status === 'fire-failed') {
                setRunStatus('Attempt recorded, but the attack command failed. Review the fire-error result and interface setup.', 'error');
            } else if (run.warning) {
                setRunStatus(`Run recorded; Target Intel refresh warning: ${run.warning}`, 'error');
            } else {
                setRunStatus('Run completed and recorded. Review the observed verdict and Target Intel.', 'ok');
            }
            if (typeof redHeimdallrLoadIntel === 'function') redHeimdallrLoadIntel(true);
        } catch (error) {
            setRunStatus(error.message || 'Scoped action failed.', 'error');
        } finally {
            updateRunButton();
        }
    }

    function renderScope() {
        const s = currentSelection();
        const box = $('red-heimdallr-actions-scope');
        const sequenceBox = $('red-heimdallr-actions-scope-sequence');
        if (!box && !sequenceBox) return;
        if (!s.ap) {
            if (box) box.innerHTML = '<div class="text-sm text-amber-200">Choose a radio in Recon before continuing.</div>';
            if (sequenceBox) sequenceBox.innerHTML = '<div class="text-amber-200">Choose a radio in Recon before building a target-aware sequence.</div>';
            const continueButton = $('red-heimdallr-actions-continue');
            if (continueButton) continueButton.disabled = true;
            renderTargetIntelScope(s);
            return;
        }
        const ssid = s.ap.ssid || '(hidden or unknown)';
        const related = Array.isArray(s.related) ? s.related : [];
        const refs = related.filter(row => row.bssid && row.bssid !== s.ap.bssid);
        const summary = `<div class="grid md:grid-cols-3 gap-3">
            <div><div class="text-[10px] uppercase text-gray-500">Network / selected radio</div><div class="font-semibold mt-1">${esc(ssid)}</div><div class="font-mono text-xs text-gray-400 mt-1">${esc(s.ap.bssid)} · ch ${esc(String(s.ap.channel ?? '?'))}</div></div>
            <div><div class="text-[10px] uppercase text-gray-500">Client scope</div><div class="font-semibold mt-1">${s.broadcast ? 'Broadcast · all clients' : (s.client ? esc(s.client) : 'Choose a client in Target Intel')}</div></div>
            <div><div class="text-[10px] uppercase text-gray-500">Sibling radios</div><div class="font-semibold mt-1">${refs.length ? `${refs.length} observed · reference only` : 'None selected'}</div>${refs.length ? `<div class="text-xs text-gray-400 mt-1">${refs.map(r => `${esc(r.bssid)} ch ${esc(String(r.channel ?? '?'))}`).join('<br>')}</div>` : ''}</div>
        </div>`;
        if (sequenceBox) sequenceBox.innerHTML = summary + '<div class="text-[10px] text-gray-400 mt-2">Sequence scope preview · execution remains one selected BSSID per run.</div>';
        if (box) box.innerHTML = `${summary}
        <div class="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-slate-700 mt-3 pt-3 text-xs">
          <label class="flex items-center gap-2"><input id="red-heimdallr-actions-broadcast" type="checkbox" class="accent-amber-500" ${s.broadcast ? 'checked' : ''}><span>Broadcast client scope <span class="text-gray-500">(all clients on selected BSSID)</span></span></label>
          <span class="text-gray-500">Run radio scope: selected BSSID only. Sibling-radio execution is not enabled yet.</span>
        </div>`;
        const continueButton = $('red-heimdallr-actions-continue');
        if (continueButton) continueButton.disabled = !s.broadcast && !s.client;
        renderTargetIntelScope(s);
        box?.querySelector('#red-heimdallr-actions-broadcast')?.addEventListener('change', event => {
            try {
                _redHeimdallrSelection.broadcast = event.target.checked;
                if (event.target.checked) _redHeimdallrSelection.client = '';
                const reconControl = $('red-heimdallr-broadcast');
                if (reconControl) reconControl.checked = event.target.checked;
                if (typeof _redHeimdallrRenderSelection === 'function') _redHeimdallrRenderSelection();
                renderScope();
            } catch (_) {}
        });
    }

    function renderTargetIntelScope(selection = currentSelection()) {
        const summary = $('red-heimdallr-target-scope');
        const next = $('red-heimdallr-intel-continue-actions');
        if (!selection.ap) {
            if (summary) summary.textContent = 'Choose a radio in Recon first.';
            if (next) next.disabled = true;
            return;
        }
        if (summary) summary.innerHTML = `<b>${esc(selection.ap.ssid || '(hidden or unknown)')}</b> · ${esc(selection.ap.bssid)} · channel ${esc(String(selection.ap.channel ?? '?'))} · ${selection.broadcast ? 'Broadcast client scope' : selection.client ? `Client ${esc(selection.client)}` : 'Choose a client below'}`;
        if (next) next.disabled = !selection.client && !selection.broadcast;
        updateRunButton();
    }

    function moveClientCardToIntel() {
        const clients = $('red-heimdallr-clients');
        const slot = $('red-heimdallr-target-clients-slot');
        const card = clients?.closest('.glass');
        if (!card || !slot) return;
        slot.appendChild(card);
        card.style.height = 'auto';
        card.style.minHeight = '0';
        card.style.maxHeight = 'min(35vh, 18rem)';
        const grid = $('red-heimdallr-aps')?.closest('.glass')?.parentElement;
        if (grid) {
            grid.classList.remove('lg:grid-cols-2');
            grid.style.gridTemplateColumns = 'minmax(0, 1fr)';
        }
    }

    function showActionMode(mode) {
        const sequence = mode === 'sequence';
        $('red-heimdallr-actions-quick')?.classList.toggle('hidden', sequence);
        $('red-heimdallr-actions-sequence')?.classList.toggle('hidden', !sequence);
        const quickTab = $('red-heimdallr-actions-tab-quick');
        const sequenceTab = $('red-heimdallr-actions-tab-sequence');
        [[quickTab, !sequence], [sequenceTab, sequence]].forEach(([tab, active]) => {
            if (!tab) return;
            tab.setAttribute('aria-selected', String(active));
            tab.className = `px-3 py-2 rounded-lg text-sm ${active ? 'bg-blue-700 text-white font-semibold' : 'bg-slate-800 text-gray-300 hover:bg-slate-700'}`;
        });
        renderScope();
        if (sequence && !loaded) loadCatalogs(false);
    }

    function renderToolList() {
        const box = $('red-heimdallr-actions-tools');
        if (!box) return;
        const detected = (Array.isArray(edition.tools) ? edition.tools : []).map(record => {
            if (typeof record === 'string') return {bin: record, name: record, category: '', path: ''};
            if (!record || typeof record !== 'object') return null;
            const bin = String(record.bin || record.tool || record.id || '');
            if (!bin) return null;
            return {bin, name: String(record.name || record.label || bin),
                category: String(record.category || ''), path: String(record.path || '')};
        }).filter(Boolean);
        const allow = new Set((playbookData.catalog?.tools || []).map(String));
        const wireless = new Set((playbookData.catalog?.wireless_tools || []).map(String));
        if (!detected.length) {
            box.innerHTML = '<div class="text-sm text-gray-400">No Arsenal tools were reported by this Ragnar instance.</div>';
            return;
        }
        box.innerHTML = detected.map(tool => {
            const usable = allow.has(tool.bin);
            const category = wireless.has(tool.bin) ? 'wireless' : (usable ? 'Engagement allowlisted' : 'detected; not in playbook allowlist');
            return `<label class="flex items-start gap-2 rounded-lg border ${usable ? 'border-slate-700' : 'border-slate-800 opacity-60'} bg-slate-900/50 p-2 text-xs">
                <input type="checkbox" data-action-tool="${esc(tool.bin)}" data-tool-filter="${esc(`${tool.name} ${tool.bin} ${tool.category}`.toLowerCase())}" ${usable ? '' : 'disabled'} ${selectedTools.has(tool.bin) ? 'checked' : ''} class="mt-0.5 accent-blue-500">
                <span class="min-w-0"><b class="break-all">${esc(tool.name)}</b><span class="block text-gray-500 mt-0.5">${esc(tool.bin)} · ${esc(category)}${tool.category ? ` · ${esc(tool.category)}` : ''}</span></span>
            </label>`;
        }).join('');
        box.querySelectorAll('[data-action-tool]').forEach(input => input.addEventListener('change', () => {
            if (input.checked) selectedTools.add(input.dataset.actionTool);
            else selectedTools.delete(input.dataset.actionTool);
            const count = $('red-heimdallr-actions-tool-count');
            if (count) count.textContent = `${selectedTools.size} selected · ${detected.length} detected`;
        }));
        const count = $('red-heimdallr-actions-tool-count');
        if (count) count.textContent = `${selectedTools.size} selected · ${detected.length} detected`;
    }

    function renderActionCatalog() {
        const box = $('red-heimdallr-actions-catalog');
        if (!box) return;
        const actions = playbookData.catalog?.actions || [];
        box.innerHTML = actions.length ? actions.map(item => `<label class="flex items-start gap-2 rounded-lg border border-slate-700 bg-slate-900/50 p-2 text-xs">
            <input type="checkbox" data-action-kind="${esc(item.action)}" class="mt-0.5 accent-blue-500">
            <span><b>${esc(item.action)}</b><span class="block text-gray-500 mt-0.5">${esc(item.phase || 'phase unavailable')}</span></span>
        </label>`).join('') : '<div class="text-sm text-gray-400">Engagement action catalog unavailable.</div>';
        box.querySelectorAll('[data-action-kind]').forEach(input => input.addEventListener('change', () => {
            if (input.checked) selectedActions.add(input.dataset.actionKind);
            else selectedActions.delete(input.dataset.actionKind);
        }));
    }

    function renderPlaybooks() {
        const select = $('red-heimdallr-actions-playbook');
        const box = $('red-heimdallr-actions-playbook-list');
        if (!select || !box) return;
        const playbooks = Array.isArray(playbookData.playbooks) ? playbookData.playbooks : [];
        select.innerHTML = '<option value="">Choose a playbook to load as a starting point…</option>' + playbooks.map(pb =>
            `<option value="${esc(pb.id)}" ${pb.valid === false ? 'disabled' : ''}>${esc(pb.name)}${pb.wireless ? ' · wireless' : ''}${pb.valid === false ? ' · invalid' : ''}</option>`).join('');
        box.textContent = `${playbooks.length} Engagement playbooks available`;
    }

    function renderSteps() {
        const box = $('red-heimdallr-actions-steps');
        if (!box) return;
        const count = $('red-heimdallr-actions-step-count');
        if (count) count.textContent = `${steps.length} step${steps.length === 1 ? '' : 's'}`;
        box.innerHTML = steps.length ? steps.map((step, index) => `<div class="rounded-lg border border-slate-700 bg-slate-900/60 p-3 mb-2">
            <div class="flex justify-between items-center gap-2"><b class="text-sm">${index + 1}. ${esc(step.action || 'step')} · ${esc(step.phase || 'diagnostics')}</b><span class="flex gap-1"><button type="button" data-step-up="${index}" class="bg-slate-700 rounded px-2" ${index === 0 ? 'disabled' : ''}>↑</button><button type="button" data-step-down="${index}" class="bg-slate-700 rounded px-2" ${index === steps.length - 1 ? 'disabled' : ''}>↓</button><button type="button" data-step-remove="${index}" class="bg-slate-700 rounded px-2">×</button></span></div>
            <label class="block text-[10px] text-gray-500 mt-2">Step parameters (JSON)<textarea data-step-params="${index}" rows="3" class="w-full bg-slate-950 border border-slate-700 rounded p-2 mt-1 font-mono text-xs">${esc(JSON.stringify(step.params || {}, null, 2))}</textarea></label>
            ${step.active ? '<span class="text-[10px] text-amber-300">Active step · gated by Engagements active-assessment setting</span>' : ''}
        </div>`).join('') : '<div class="text-sm text-gray-400 p-3">Add selected Arsenal tools, Engagement actions, or load an existing playbook to start.</div>';
        box.querySelectorAll('[data-step-up]').forEach(button => button.addEventListener('click', () => moveStep(+button.dataset.stepUp, -1)));
        box.querySelectorAll('[data-step-down]').forEach(button => button.addEventListener('click', () => moveStep(+button.dataset.stepDown, 1)));
        box.querySelectorAll('[data-step-remove]').forEach(button => button.addEventListener('click', () => { steps.splice(+button.dataset.stepRemove, 1); renderSteps(); }));
        box.querySelectorAll('[data-step-params]').forEach(area => area.addEventListener('change', () => {
            try { steps[+area.dataset.stepParams].params = JSON.parse(area.value || '{}'); area.classList.remove('border-red-500'); }
            catch (_) { area.classList.add('border-red-500'); setMessage('A step has invalid JSON parameters.', 'error'); }
        }));
    }

    function moveStep(index, delta) {
        const next = index + delta;
        if (next < 0 || next >= steps.length) return;
        [steps[index], steps[next]] = [steps[next], steps[index]];
        renderSteps();
    }

    function actionPhase(action) {
        const entry = (playbookData.catalog?.actions || []).find(row => row.action === action);
        const phase = entry?.phase || 'diagnostics';
        return ['discovery', 'diagnostics', 'assessment', 'reporting'].includes(phase) ? phase :
            (phase.includes('discovery') ? 'discovery' : phase.includes('assessment') ? 'assessment' : phase.includes('reporting') ? 'reporting' : 'diagnostics');
    }

    function addSelectedActions() {
        const template = {
            nmap: {ports: 'top-100', service_version: true, timing: 'T3'},
            posture: {},
            nuclei: {severity: ['medium', 'high']},
            command: {tool: [...selectedTools][0] || '', args: ['{iface}']},
            report: {}
        };
        selectedActions.forEach(action => {
            if (steps.some(step => step.action === action)) return;
            steps.push({phase: actionPhase(action), action, params: {...(template[action] || {})}, ...(action === 'nuclei' ? {active: true} : {})});
        });
        selectedActions.clear();
        document.querySelectorAll('[data-action-kind]').forEach(input => { input.checked = false; });
        renderSteps();
    }

    function buildSpecFromSteps() {
        const name = ($('red-heimdallr-actions-name')?.value || '').trim();
        if (!name) throw new Error('Enter a Playbook name.');
        if (!steps.length) throw new Error('Add at least one step.');
        const wirelessTools = new Set(playbookData.catalog?.wireless_tools || []);
        const hasWirelessCommand = steps.some(step => step.action === 'command' && wirelessTools.has(step.params?.tool));
        const hasIpAction = steps.some(step => ['nmap', 'posture', 'nuclei'].includes(step.action) ||
            (step.action === 'command' && !wirelessTools.has(step.params?.tool)));
        if (hasWirelessCommand && hasIpAction) {
            throw new Error('This Playbook mixes wireless-radio and IP-scope steps. Save those as separate Playbooks so each run has one clear target scope.');
        }
        const s = currentSelection();
        const wireless = hasWirelessCommand;
        const spec = {name, description: 'Authored from Heimdallr Actions; review scope and parameters before running.', steps: steps.map(step => ({...step}))};
        if (wireless) spec.wireless = true;
        if (s.ap && wireless) {
            spec.description += ` Target context: ${s.ap.bssid} ch ${s.ap.channel ?? '?'}` +
                (s.broadcast ? ' · explicit broadcast client scope.' : s.client ? ` · client ${s.client}.` : '.');
        }
        return spec;
    }

    async function buildFromTools() {
        if (!selectedTools.size) return setMessage('Select one or more detected tools first.', 'error');
        const name = ($('red-heimdallr-actions-name')?.value || '').trim();
        if (!name) return setMessage('Enter a Playbook name first.', 'error');
        setMessage('Building a preview from the selected Arsenal tools…');
        try {
            const response = await fetch('/api/ulfberht/playbooks', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name, tools: [...selectedTools], preview: true,
                    description: 'Authored from Heimdallr Actions; review scope and parameters before running.'})});
            const data = await response.json();
            if (!response.ok || !data.success || !data.spec) throw new Error(data.error || 'Arsenal preview failed.');
            steps = Array.isArray(data.spec.steps) ? data.spec.steps.map(step => ({...step})) : [];
            renderSteps(); setMessage(`Loaded ${steps.length} generated step(s) into the editor. Nothing was saved or started.`, 'ok');
        } catch (error) { setMessage(error.message || 'Could not build Arsenal preview.', 'error'); }
    }

    function loadSelectedPlaybook() {
        const id = $('red-heimdallr-actions-playbook')?.value;
        const pb = (playbookData.playbooks || []).find(row => row.id === id && row.valid !== false);
        if (!pb) return setMessage('Choose a valid playbook.', 'error');
        chosenPlaybook = pb.id;
        $('red-heimdallr-actions-name').value = `${pb.name} · Heimdallr draft`;
        steps = (pb.steps || []).map(step => JSON.parse(JSON.stringify(step)));
        renderSteps(); setMessage(`Loaded “${pb.name}” as an editable draft. The original is unchanged.`, 'ok');
    }

    async function savePlaybook() {
        try {
            const spec = buildSpecFromSteps();
            setMessage('Validating and saving Playbook…');
            const response = await fetch('/api/ulfberht/playbooks', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name: spec.name, playbook: spec})});
            const data = await response.json();
            if (!response.ok || !data.success) throw new Error(data.error || 'Playbook save failed.');
            setMessage(`Saved “${data.file || spec.name}” to the Engagements library. Saving did not start a run.`, 'ok');
            await loadCatalogs(true);
            if (typeof ulfLoadPlaybooks === 'function') ulfLoadPlaybooks();
        } catch (error) { setMessage(error.message || 'Could not save Playbook.', 'error'); }
    }

    async function draftWithAi() {
        const name = ($('red-heimdallr-actions-name')?.value || '').trim();
        const instruction = ($('red-heimdallr-actions-ai-instruction')?.value || '').trim();
        if (!instruction && !selectedTools.size) return setMessage('Describe the sequence or select Arsenal tools first.', 'error');
        setMessage('Asking the configured Ulfberht AI to draft a Playbook…');
        try {
            const response = await fetch('/api/ulfberht/playbooks', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ai_generate: true, name, tools: [...selectedTools], instruction})});
            const data = await response.json();
            if (data.no_ai && data.prompt) {
                $('red-heimdallr-actions-ai-prompt').value = data.prompt;
                $('red-heimdallr-actions-ai-prompt-wrap').classList.remove('hidden');
                return setMessage('No AI endpoint is configured. A copyable prompt is available below.', '');
            }
            if (!response.ok || !data.success || !data.spec) throw new Error(data.error || 'AI draft failed.');
            $('red-heimdallr-actions-name').value = data.spec.name || name;
            steps = Array.isArray(data.spec.steps) ? data.spec.steps.map(step => ({...step})) : [];
            renderSteps(); setMessage(`AI draft loaded with ${steps.length} step(s). Review and edit before saving.`, 'ok');
        } catch (error) { setMessage(error.message || 'AI draft failed.', 'error'); }
    }

    function renderPlaybookList() {
        const box = $('red-heimdallr-actions-playbooks');
        if (!box) return;
        const rows = playbookData.playbooks || [];
        box.innerHTML = rows.length ? rows.map(pb => `<div class="flex items-center justify-between gap-3 border-b border-slate-800 py-2 text-xs"><span><b>${esc(pb.name)}</b><span class="text-gray-500"> · ${esc(pb.source || 'Engagements')}${pb.wireless ? ' · wireless' : ''}</span></span><span class="${pb.valid === false ? 'text-amber-300' : 'text-emerald-300'}">${pb.valid === false ? 'needs repair' : `${(pb.steps || []).length} steps`}</span></div>`).join('') : '<div class="text-sm text-gray-400">No Engagement playbooks returned.</div>';
    }

    async function loadCatalogs(force) {
        if (loaded && !force) return;
        setMessage('Loading detected tools and Engagement playbooks…');
        try {
            const [editionResponse, playbookResponse] = await Promise.all([
                fetch('/api/edition' + (force ? '?refresh=1' : ''), {cache: 'no-store'}),
                fetch('/api/ulfberht/playbooks', {cache: 'no-store'})
            ]);
            if (!editionResponse.ok) throw new Error(`Arsenal tool inventory unavailable (${editionResponse.status}).`);
            if (!playbookResponse.ok) throw new Error(`Engagement catalog unavailable (${playbookResponse.status}).`);
            edition = await editionResponse.json(); playbookData = await playbookResponse.json();
            if (!edition.is_ulfberht && !edition.is_security_distro) throw new Error('Arsenal tools are available only on the Ulfberht edition.');
            if (!playbookData.enabled) throw new Error(playbookData.error || 'Engagement catalog is disabled.');
            renderToolList(); renderActionCatalog(); renderPlaybooks(); renderPlaybookList(); renderScope();
            loaded = true;
            const detectedCount = (edition.tools || []).length;
            const playbookCount = (playbookData.playbooks || []).length;
            setMessage(`Loaded ${detectedCount} detected Arsenal tools, ${(playbookData.catalog?.actions || []).length} Engagement action types, and ${playbookCount} playbooks.`, 'ok');
        } catch (error) { setMessage(error.message || 'Could not load the sequence builder catalogs.', 'error'); }
    }

    function showSection(section) {
        const names = ['recon', 'intel', 'actions', 'settings'];
        names.forEach(name => {
            $(`red-heimdallr-section-${name}`)?.classList.toggle('hidden', name !== section);
            const tab = $(`red-heimdallr-tab-${name}`);
            if (tab) {
                tab.setAttribute('aria-selected', String(name === section));
                tab.className = name === section
                    ? 'px-3 py-2 rounded-lg bg-sky-600 text-white font-semibold transition-colors'
                    : 'px-3 py-2 rounded-lg bg-slate-700 text-gray-200 hover:bg-slate-600 transition-colors';
            }
        });
        moveClientCardToIntel();
        renderTargetIntelScope();
        if (section === 'intel' && typeof redHeimdallrLoadIntel === 'function' &&
            (typeof _redHeimdallrIntelLoaded === 'undefined' || !_redHeimdallrIntelLoaded)) redHeimdallrLoadIntel(false);
        if (section === 'actions') { renderScope(); if (!loaded) loadCatalogs(false); }
        if (section === 'settings') loadSettingsStatus();
    }

    function updateState(label, value, latest) {
        if (!value || !latest) return 'Version status unavailable';
        if (value === latest) return 'Up to date';
        const numeric = item => /^\d+\.\d+\.\d+$/.test(item) ? item.split('.').map(Number) : null;
        const have = numeric(value), offered = numeric(latest);
        if (have && offered && have.some((part, index) => part !== offered[index])) {
            for (let index = 0; index < have.length; index++) {
                if (have[index] !== offered[index]) return have[index] > offered[index] ? 'Installed version is newer' : 'Update available';
            }
        }
        return 'Update available';
    }

    function setSettingsCardState(key, label) {
        const node = $(`red-heimdallr-settings-${key}-state`);
        if (!node) return;
        node.textContent = uiLabel(label);
        const tone = /up to date|current|ready to update/i.test(label) ? 'bg-emerald-700 text-emerald-100' :
            /update available/i.test(label) ? 'bg-amber-600 text-white' :
            /blocked|unavailable|ahead|newer|failed/i.test(label) ? 'bg-slate-700 text-gray-200' : 'bg-slate-700 text-gray-200';
        node.className = `inline-flex items-center rounded px-2 py-1 text-xs ${tone}`;
    }

    function loadSettingsStatus() {
        if (settingsLoad) return settingsLoad;
        settingsLoad = loadSettingsStatusOnce().finally(() => {
            settingsLoad = null;
            syncReviewButtons();
        });
        syncReviewButtons();
        return settingsLoad;
    }

    async function loadEnrichmentSetting() {
        const checkbox = $('red-heimdallr-enrich-unmanaged');
        const note = $('red-heimdallr-enrich-status');
        if (!checkbox || !note) return;
        try {
            const response = await fetch('/api/ulfberht/heimdallr/inventory-settings', {cache: 'no-store'});
            const data = await response.json();
            if (!response.ok || !data.ok) throw new Error(data.error || 'Could not load enrichment setting.');
            checkbox.checked = data.enrich_unmanaged === true;
            note.textContent = checkbox.checked ? 'Enabled · persists until you turn it off.' : 'Disabled · unmanaged-network names are not enriched.';
        } catch (error) {
            checkbox.disabled = true;
            note.textContent = error.message || 'Could not load enrichment setting.';
        }
    }

    async function saveEnrichmentSetting(enabled) {
        const checkbox = $('red-heimdallr-enrich-unmanaged');
        const note = $('red-heimdallr-enrich-status');
        if (!checkbox || !note) return;
        checkbox.disabled = true;
        note.textContent = 'Saving setting…';
        try {
            const response = await fetch('/api/ulfberht/heimdallr/inventory-settings', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({enrich_unmanaged: enabled})
            });
            const data = await response.json();
            if (!response.ok || !data.ok || data.enrich_unmanaged !== enabled)
                throw new Error(data.error || 'Could not save enrichment setting.');
            note.textContent = enabled ? 'Enabled · persists until you turn it off.' : 'Disabled · unmanaged-network names are not enriched.';
        } catch (error) {
            checkbox.checked = !enabled;
            note.textContent = error.message || 'Could not save enrichment setting.';
        } finally {
            checkbox.disabled = false;
        }
    }

    async function loadSettingsStatusOnce() {
        const note = $('red-heimdallr-settings-updated');
        try {
            const response = await fetch('/api/ulfberht/heimdallr/settings-status', {cache: 'no-store'});
            const data = await response.json();
            if (!response.ok || !data.enabled) throw new Error(data.error || 'Settings status is unavailable.');
            const u = data.updates || {};
            const latest = u.latest || {};
            const autoControl = $('red-heimdallr-settings-auto');
            if (autoControl) {
                autoControl.checked = data.automatic_checks !== false;
                autoControl.disabled = data.automatic_checks == null;
            }
            const installed = u.installed || {};
            const fwReady = data.firmware_ready || {};
            const fwButton = $('red-heimdallr-settings-firmware-install');
            const fwProgress = $('red-heimdallr-settings-firmware-progress');
            const firmwareCurrent = !!(data.firmware && latest.firmware && data.firmware === latest.firmware);
            const firmwareAvailable = !!(data.can_update_firmware && fwReady.ok === true &&
                data.firmware && latest.firmware && !firmwareCurrent);
            if (fwButton) fwButton.classList.toggle('hidden', !firmwareAvailable);
            if (fwProgress && !fwProgress.dataset.running && !fwProgress.textContent) fwProgress.classList.add('hidden');
            const installedRagnar = data.ragnar_commit ? String(data.ragnar_commit) : '';
            const latestRagnar = data.ragnar_latest_commit ? String(data.ragnar_latest_commit) : '';
            const ragnarState = installedRagnar && latestRagnar && latestRagnar.startsWith(installedRagnar)
                ? 'current' : data.ragnar_update_state;
            const cards = [
                {key: 'software', current: data.bridge || installed.bridge, latest: latest.bridge,
                 extra: `Ulfberht integration revision ${data.red_commit || 'unknown'} · install readiness not assessed`,
                 state: updateState('bridge', data.bridge || installed.bridge, latest.bridge)},
                {key: 'firmware', current: data.firmware || installed.firmware, latest: latest.firmware,
                 extra: firmwareCurrent ? 'Firmware is current; no update is needed.' :
                    firmwareAvailable ? `Ready to update the connected sensor (${fwReady.device || 'device identity verified'}).` :
                    ((data.firmware_blockers || []).length ? (data.firmware_blockers || []).join(' ') : 'Firmware readiness is not available; run Check for Updates again.'),
                 state: firmwareCurrent ? 'Up to date' : firmwareAvailable ? 'Update available' :
                    ((data.firmware_blockers || []).length ? 'Readiness blocked' :
                        updateState('firmware', data.firmware || installed.firmware, latest.firmware))},
                {key: 'ragnar', current: data.ragnar_commit, latest: data.ragnar_latest_commit,
                 extra: uiLabel(data.ragnar_update_error || (data.ragnar_branch ? `Branch ${data.ragnar_branch} · Ulfbehrt patch readiness not assessed.` : 'Ulfbehrt patch readiness not assessed.')),
                 state: ({current: 'Up to date', update: 'Update available', ahead: 'Installed revision is ahead'})[ragnarState] || 'Latest unavailable'}
            ];
            for (const card of cards) {
                const versionNode = $(`red-heimdallr-settings-${card.key}-version`);
                const noteNode = $(`red-heimdallr-settings-${card.key}-note`);
                setSettingsCardState(card.key, card.state);
                const short = value => value ? String(value).slice(0, 7) : 'not available';
                if (versionNode) versionNode.textContent = `Installed: ${short(card.current)} · Latest checked: ${short(card.latest)}`;
                if (noteNode) noteNode.textContent = uiLabel(card.extra);
            }
            if (note) note.textContent = uiLabel(u.checked ? `Last release check: ${new Date(u.checked * 1000).toLocaleString()}${u.ok ? '' : ` · ${u.error || 'check failed'}`}` : 'No published update-check result is available yet.');
            await loadSoftwareUpdatePreview();
            await loadRagnarUpdatePreview(data);
        } catch (error) {
            if (note) note.textContent = error.message || 'Could not load update status.';
        }
    }

    function showUpdateResult(progress, saved, kind) {
        if (!progress) return;
        const key = 'heimdallr-dismissed-' + kind + '-result';
        const request = String(saved.request_at || '');
        const running = ['queued', 'running'].includes(saved.state);
        let dismissed = '';
        try { dismissed = localStorage.getItem(key) || ''; } catch (_) {}
        let dismiss = progress.nextElementSibling;
        if (!dismiss || dismiss.dataset.updateDismiss !== '1') {
            dismiss = document.createElement('button');
            dismiss.type = 'button';
            dismiss.dataset.updateDismiss = '1';
            dismiss.className = 'hidden text-xs text-gray-400 mt-2';
            dismiss.textContent = 'Dismiss update result';
            progress.insertAdjacentElement('afterend', dismiss);
        }
        progress.classList.toggle('hidden', !running && dismissed === request);
        dismiss.classList.toggle('hidden', running || dismissed === request);
        dismiss.onclick = () => {
            try { localStorage.setItem(key, request); } catch (_) {}
            progress.classList.add('hidden');
            dismiss.classList.add('hidden');
        };
    }

    async function loadSoftwareUpdatePreview() {
        const button = $('red-heimdallr-settings-software-install');
        const state = $('red-heimdallr-settings-software-state');
        const note = $('red-heimdallr-settings-software-note');
        const progress = $('red-heimdallr-settings-software-progress');
        if (!button) return;
        try {
            const statusResponse = await fetch('/api/ulfberht/heimdallr/settings/software-status', {cache: 'no-store'});
            const saved = (await statusResponse.json()).update || {};
            const recent = saved.what === 'software' && Date.now() / 1000 - Number(saved.request_at || 0) < 86400;
            if (recent && progress) {
                showUpdateResult(progress, saved, 'software');
                progress.textContent = [uiLabel(saved.message || 'Heimdallr software update status'),
                    ...Object.entries(saved.steps || {}).map(([name, row]) =>
                        (row.state || 'waiting') + ' · ' + name + ': ' + uiLabel(row.message || ''))].join('\n');
                if (['queued', 'running'].includes(saved.state)) {
                    progress.dataset.running = '1';
                    button.disabled = true;
                    void followSoftwareUpdate(Number(saved.request_at), progress);
                }
            }
            const response = await fetch('/api/ulfberht/heimdallr/settings/software-preview', {cache: 'no-store'});
            const data = await response.json();
            if (!response.ok || !data.ok) throw new Error(data.error || 'Heimdallr software readiness is unavailable.');
            const plan = data.preview || {};
            const version = $('red-heimdallr-settings-software-version');
            if (version) {
                version.classList.add('whitespace-pre-line');
                version.textContent = `Bridge: ${plan.bridge_current || 'unknown'} → ${plan.bridge_latest || 'unknown'}\nHeimdallr patch: ${plan.patch_current || 'unknown'} → ${plan.patch_latest || 'unknown'}`;
            }
            button.classList.toggle('hidden', plan.ok !== true);
            if (state) setSettingsCardState('software', plan.ok ? 'Update available' :
                ((plan.blockers || []).some(item => item.includes('already current')) ? 'Up to date' : 'Readiness blocked'));
            if (note) {
                if (plan.ok) note.textContent = 'Ready: Bridge ' + plan.bridge_current + ' → ' + plan.bridge_latest +
                    '; Heimdallr patch ' + plan.patch_current + ' → ' + plan.patch_latest + '.';
                else if ((plan.blockers || []).length === 1 && plan.blockers[0].includes('already current'))
                    note.textContent = 'Heimdallr Bridge and Heimdallr patch are up to date.';
                else note.textContent = uiLabel((plan.blockers || ['Update readiness check did not pass.']).join(' '));
            }
            if (progress && !progress.dataset.running && !progress.textContent) progress.classList.add('hidden');
        } catch (error) {
            button.classList.add('hidden');
            if (state) state.textContent = 'Readiness unavailable';
            if (note) note.textContent = uiLabel(error.message || 'Could not check Heimdallr software readiness.');
        }
    }

    async function followSoftwareUpdate(requestAt, progress) {
        if (softwarePollRequest === requestAt) return;
        softwarePollRequest = requestAt;
        const button = $('red-heimdallr-settings-software-install');
        const deadline = Date.now() + 25 * 60 * 1000;
        try {
            while (Date.now() < deadline) {
                await new Promise(resolve => setTimeout(resolve, 2500));
                try {
                    const response = await fetch('/api/ulfberht/heimdallr/settings/software-status', {cache: 'no-store'});
                    const data = await response.json();
                    const update = data.update || {};
                    if (update.what !== 'software' || Number(update.request_at || 0) !== requestAt) continue;
                    progress.textContent = [uiLabel(update.message || 'Heimdallr software update is running…'),
                        ...Object.entries(update.steps || {}).map(([name, row]) =>
                            (row.state || 'waiting') + ' · ' + name + ': ' + uiLabel(row.message || ''))].join('\n');
                    if (['done', 'nothing', 'failed', 'refused', 'rolled_back'].includes(update.state)) {
                        delete progress.dataset.running;
                        showUpdateResult(progress, update, 'software');
                        await loadSettingsStatus();
                        return;
                    }
                } catch (_) {
                    progress.textContent = 'The Bridge or Ragnar service is restarting; waiting for update status to return…';
                }
            }
            progress.textContent = 'The updater has not reported a final result yet. Refresh Heimdallr status before retrying.';
        } finally {
            if (softwarePollRequest === requestAt) softwarePollRequest = null;
            delete progress.dataset.running;
            syncReviewButtons();
        }
    }

    async function updateHeimdallrSoftware() {
        const button = $('red-heimdallr-settings-software-install');
        const progress = $('red-heimdallr-settings-software-progress');
        if (!button || !progress || settingsLoad || releaseCheckRunning || softwareReviewBusy) return;
        softwareReviewBusy = true;
        syncReviewButtons();
        progress.classList.remove('hidden');
        try {
            const previewResponse = await fetch('/api/ulfberht/heimdallr/settings/software-preview', {cache: 'no-store'});
            const payload = await previewResponse.json();
            const plan = payload.preview || {};
            if (!previewResponse.ok || !payload.ok || !plan.ok) {
                throw new Error((plan.blockers || [payload.error || 'Heimdallr software update preflight refused.']).join(' '));
            }
            const prompt = 'This will update Heimdallr Bridge and the Heimdallr patch together. The updater checks the Bridge source, backs up the installed Bridge, applies the catalogued Heimdallr patch to this Ragnar revision, and verifies both services. It restores the previous files and patch if a health check fails.\n\nBridge: ' +
                plan.bridge_current + ' → ' + plan.bridge_latest + '\nHeimdallr patch: ' + plan.patch_current + ' → ' +
                plan.patch_latest + '\nRagnar revision: ' + String(plan.ragnar_commit).slice(0, 7) + '\n\nStart the update?';
            if (!window.confirm(prompt)) { progress.classList.add('hidden'); return; }
            const response = await fetch('/api/ulfberht/heimdallr/settings/software-start', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({confirmed: true, expected_bridge: plan.bridge_latest, expected_patch: plan.patch_latest})
            });
            const started = await response.json();
            if (!response.ok || !started.ok) throw new Error(started.error || 'Could not start Heimdallr software update.');
            progress.dataset.running = '1';
            await followSoftwareUpdate(Number(started.request_at), progress);
        } catch (error) {
            progress.textContent = uiLabel(error.message || 'Heimdallr software update did not start.');
        } finally {
            delete progress.dataset.running;
            softwareReviewBusy = false;
            syncReviewButtons();
        }
    }

    async function refreshIeeeManufacturerList() {
        const button = $('red-heimdallr-settings-oui-refresh');
        const note = $('red-heimdallr-settings-oui-note');
        if (!button || button.disabled) return;
        button.disabled = true;
        button.textContent = 'Refreshing IEEE list…';
        if (note) note.textContent = 'Downloading and validating IEEE MA-L, MA-M, and MA-S assignments…';
        try {
            const response = await fetch('/api/ulfberht/heimdallr/settings/oui-refresh', {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'
            });
            const data = await response.json();
            if (!response.ok || !data.ok) throw new Error(data.error || 'IEEE manufacturer-list refresh failed.');
            const result = data.refresh || {};
            const counts = result.counts || {};
            if (note) note.textContent = (result.changed ? 'IEEE snapshot refreshed · ' : 'IEEE snapshot is already current · ') +
                (result.generated || 'unknown date') + ' · MA-L ' + (counts['MA-L'] || 0).toLocaleString() +
                ' · MA-M ' + (counts['MA-M'] || 0).toLocaleString() + ' · MA-S ' + (counts['MA-S'] || 0).toLocaleString() +
                ' · ' + Number(result.records || 0).toLocaleString() + ' prefixes. Existing list was kept if refresh failed.';
            if (typeof loadRedHeimdallr === 'function') loadRedHeimdallr(true);
        } catch (error) {
            if (note) note.textContent = uiLabel('IEEE snapshot was not changed: ' + (error.message || 'refresh failed'));
        } finally {
            button.disabled = false;
            button.textContent = 'Refresh IEEE manufacturer list';
        }
    }

    async function loadRagnarUpdatePreview(settings) {
        const button = $('red-heimdallr-settings-ragnar-install');
        const ready = $('red-heimdallr-settings-ragnar-ready');
        const note = $('red-heimdallr-settings-ragnar-note');
        const progress = $('red-heimdallr-settings-ragnar-progress');
        if (!button) return;
        try {
            const statusResponse = await fetch('/api/ulfberht/heimdallr/settings/ragnar-status', {cache: 'no-store'});
            const saved = (await statusResponse.json()).update || {};
            const freshSaved = saved.what === 'ragnar' && Date.now() / 1000 - Number(saved.request_at || 0) < 86400;
            if (freshSaved && progress) {
                showUpdateResult(progress, saved, 'ragnar');
                const rows = Object.entries(saved.steps || {}).map(([name, row]) => `${row.state || 'waiting'} · ${name}: ${uiLabel(row.message || '')}`);
                progress.textContent = [uiLabel(saved.message || 'Ragnar update status'), ...rows].join('\n');
                if (['queued', 'running'].includes(saved.state)) {
                    progress.dataset.running = '1';
                    button.disabled = true;
                    void followRagnarUpdate(Number(saved.request_at), progress);
                }
            }
            const response = await fetch('/api/ulfberht/heimdallr/settings/ragnar-preview', {cache: 'no-store'});
            const payload = await response.json();
            if (!response.ok || !payload.ok) throw new Error(payload.error || 'Ragnar update readiness is unavailable.');
            const plan = payload.preview || {};
            const available = settings.ragnar_update_state === 'update';
            button.classList.toggle('hidden', !(available && plan.ok === true));
            if (ready) setSettingsCardState('ragnar', available ? (plan.ok ? 'Update ready' : 'Update blocked') :
                (settings.ragnar_update_state === 'current' ? 'Up to date' : 'No compatible update'));
            if (note) {
                if (available && plan.ok) note.textContent = uiLabel(`Branch ${plan.branch || 'main'} · Ragnar ${String(plan.current).slice(0, 7)} → ${String(plan.latest).slice(0, 7)} · Heimdallr patch ${plan.current_patch} → ${plan.target_patch}.`);
                else if (available) note.textContent = uiLabel((plan.blockers || ['Heimdallr patch readiness check did not pass.']).join(' '));
                else if ((settings.ragnar_update_state === 'current') ||
                    (settings.ragnar_commit && settings.ragnar_latest_commit &&
                     String(settings.ragnar_latest_commit).startsWith(String(settings.ragnar_commit)))) {
                    note.textContent = 'Ragnar is up to date.';
                } else note.textContent = uiLabel((plan.blockers || ['No newer compatible Ragnar release is available.']).join(' '));
            }
            if (progress && !progress.dataset.running && !progress.textContent) progress.classList.add('hidden');
        } catch (error) {
            button.classList.add('hidden');
            if (ready) ready.textContent = 'Readiness unavailable';
            if (note) note.textContent = uiLabel(error.message || 'Could not check Heimdallr patch readiness.');
        }
    }

    async function followRagnarUpdate(requestAt, progress) {
        if (ragnarPollRequest === requestAt) return;
        ragnarPollRequest = requestAt;
        const button = $('red-heimdallr-settings-ragnar-install');
        const deadline = Date.now() + 12 * 60 * 1000;
        try {
            while (Date.now() < deadline) {
                await new Promise(resolve => setTimeout(resolve, 2500));
                try {
                    const response = await fetch('/api/ulfberht/heimdallr/settings/ragnar-status', {cache: 'no-store'});
                    const data = await response.json();
                    const update = data.update || {};
                    if (update.what !== 'ragnar' || Number(update.request_at || 0) !== requestAt) continue;
                    const rows = Object.entries(update.steps || {}).map(([name, row]) => `${row.state || 'waiting'} · ${name}: ${uiLabel(row.message || '')}`);
                    progress.textContent = [uiLabel(update.message || 'Ragnar update is running…'), ...rows].join('\n');
                    if (['done', 'nothing', 'failed', 'refused', 'rolled_back'].includes(update.state)) {
                        delete progress.dataset.running;
                        showUpdateResult(progress, update, 'ragnar');
                        await loadSettingsStatus();
                        return;
                    }
                } catch (_) {
                    progress.textContent = 'Ragnar is restarting; waiting for the Settings page and update status to return…';
                }
            }
            progress.textContent = 'The Ragnar updater has not reported a final result yet. Refresh Heimdallr status before retrying.';
        } finally {
            if (ragnarPollRequest === requestAt) ragnarPollRequest = null;
            delete progress.dataset.running;
            syncReviewButtons();
        }
    }

    async function updateRagnar() {
        const button = $('red-heimdallr-settings-ragnar-install');
        const progress = $('red-heimdallr-settings-ragnar-progress');
        if (!button || !progress || settingsLoad || releaseCheckRunning || ragnarReviewBusy) return;
        ragnarReviewBusy = true;
        syncReviewButtons();
        progress.classList.remove('hidden');
        try {
            const previewResponse = await fetch('/api/ulfberht/heimdallr/settings/ragnar-preview', {cache: 'no-store'});
            const payload = await previewResponse.json();
            const plan = payload.preview || {};
            if (!previewResponse.ok || !payload.ok || !plan.ok) {
                throw new Error((plan.blockers || [payload.error || 'Ragnar update preflight refused.']).join(' '));
            }
            const warning = uiLabel(`Ragnar will be updated with the reviewed Heimdallr patch. The current patch will be removed, Ragnar will fast-forward to the checked revision, the matching Heimdallr patch will be applied, and Ragnar will restart. A health check runs afterward; the updater attempts to restore the previous revision and patch if anything fails.\n\nRagnar: ${String(plan.current).slice(0, 7)} → ${String(plan.latest).slice(0, 7)}\nHeimdallr patch: ${plan.current_patch} → ${plan.target_patch}\nBranch: ${plan.branch}\n\nStart this Ragnar update?`);
            if (!window.confirm(warning)) { progress.classList.add('hidden'); return; }
            const startResponse = await fetch('/api/ulfberht/heimdallr/settings/ragnar-start', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({confirmed: true, expected_commit: plan.latest})
            });
            const started = await startResponse.json();
            if (!startResponse.ok || !started.ok) throw new Error(started.error || 'Could not start Ragnar update.');
            progress.dataset.running = '1';
            await followRagnarUpdate(Number(started.request_at), progress);
        } catch (error) {
            progress.textContent = uiLabel(error.message || 'Ragnar update did not start.');
        } finally {
            delete progress.dataset.running;
            ragnarReviewBusy = false;
            syncReviewButtons();
        }
    }

    async function saveAutoUpdateChecks(enabled) {
        const response = await fetch('/api/ulfberht/heimdallr/settings', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({check_updates: !!enabled})
        });
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.error || 'Could not save automatic update checks.');
        const note = $('red-heimdallr-settings-updated');
        if (note) note.textContent = enabled ? 'Automatic release checks are on (every 6 hours).' : 'Automatic release checks are off.';
    }

    async function requestUpdateCheck() {
        if (releaseCheckRunning) return;
        releaseCheckRunning = true;
        syncReviewButtons();
        const buttons = ['software', 'firmware', 'ragnar']
            .map(key => $(`red-heimdallr-settings-${key}-check`)).filter(Boolean);
        const note = $('red-heimdallr-settings-updated');
        buttons.forEach(button => { button.disabled = true; });
        if (note) note.textContent = 'Requesting a read-only release check…';
        try {
            const before = Number((await (await fetch('/api/ulfberht/heimdallr/settings-status', {cache: 'no-store'})).json()).updates?.checked || 0);
            const response = await fetch('/api/ulfberht/heimdallr/settings', {
                method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({check_now: true})
            });
            const data = await response.json();
            if (!response.ok || !data.ok) throw new Error(data.error || 'Could not request a release check.');
            const deadline = Date.now() + 65000;
            while (Date.now() < deadline) {
                await new Promise(resolve => setTimeout(resolve, 2500));
                const statusResponse = await fetch('/api/ulfberht/heimdallr/settings-status', {cache: 'no-store'});
                const status = await statusResponse.json();
                if (Number(status.updates?.checked || 0) > before) {
                    await loadSettingsStatus();
                    return;
                }
            }
            await loadSettingsStatus();
            if (note) note.textContent = 'The bridge has not completed the check yet. Confirm the bridge service is running, then refresh status.';
        } catch (error) {
            if (note) note.textContent = error.message || 'Could not check for updates.';
        } finally {
            buttons.forEach(button => { button.disabled = false; });
            releaseCheckRunning = false;
            syncReviewButtons();
        }
    }

    function renderDiagnostics(rows) {
        const container = $('red-heimdallr-diagnostics-results');
        if (!container) return;
        while (container.firstChild) container.removeChild(container.firstChild);
        const styles = {
            ok: 'border-emerald-800 bg-emerald-950/30 text-emerald-200',
            check: 'border-amber-800 bg-amber-950/30 text-amber-200',
            info: 'border-slate-700 bg-slate-900/50 text-gray-300',
            failed: 'border-red-900 bg-red-950/30 text-red-200'
        };
        rows.forEach(row => {
            const card = document.createElement('div');
            card.className = `rounded-lg border p-3 text-xs ${styles[row.state] || styles.info}`;
            const heading = document.createElement('div');
            heading.className = 'font-semibold';
            heading.textContent = `${row.state === 'ok' ? 'OK' : row.state === 'failed' ? 'Failed' : row.state === 'check' ? 'Check' : 'Info'} · ${row.label}`;
            const detail = document.createElement('p');
            detail.className = 'mt-1 opacity-90';
            detail.textContent = row.detail;
            card.append(heading, detail);
            container.appendChild(card);
        });
    }

    async function runSetupDiagnostics() {
        const button = $('red-heimdallr-diagnostics-run');
        const panel = $('red-heimdallr-diagnostics');
        const note = $('red-heimdallr-diagnostics-note');
        if (!button || button.disabled) return;
        if (panel) panel.open = true;
        button.disabled = true;
        if (note) note.textContent = 'Running read-only checks…';
        const read = async path => {
            try {
                const response = await fetch(path, {cache: 'no-store'});
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
                return {ok: true, data};
            } catch (error) {
                return {ok: false, error: error.message || 'Request failed.'};
            }
        };
        try {
            const [home, settings, runner, report] = await Promise.all([
                read('/api/ulfberht/heimdallr'),
                read('/api/ulfberht/heimdallr/settings-status'),
                read('/api/ulfberht/heimdallr/action-interfaces'),
                read('/api/ulfberht/heimdallr/target-intel')
            ]);
            const rows = [];
            if (!home.ok || home.data.enabled === false) {
                rows.push({state: 'failed', label: 'Bridge status access', detail: home.error || home.data.error || 'The Heimdallr status route is unavailable.'});
            } else if (!home.data.installed) {
                rows.push({state: 'check', label: 'Bridge status access', detail: 'No Bridge status snapshot is available yet.'});
            } else {
                rows.push({state: 'ok', label: 'Bridge status access', detail: 'Ragnar can read the Heimdallr status and inventory files.'});
                const sensor = home.data.sensor || {};
                const sensorState = sensor.connected ? 'connected' : sensor.stale ? 'status is stale' : (sensor.state || 'not connected');
                const sensorAge = sensor.age_seconds !== null && sensor.age_seconds !== undefined && Number.isFinite(Number(sensor.age_seconds))
                    ? ` · last heard ${Math.round(Number(sensor.age_seconds))}s ago` : '';
                rows.push({state: sensor.connected ? 'ok' : 'check', label: 'Sensor link', detail: `${sensorState}${sensorAge}.`});
                rows.push({state: sensor.bridge_version && sensor.firmware_version ? 'ok' : 'check', label: 'Installed versions', detail: `Bridge ${sensor.bridge_version || 'unknown'} · firmware ${sensor.firmware_version || 'unknown'} · Heimdallr patch ${sensor.patch_version || 'unknown'}.`});
            }
            if (!settings.ok || settings.data.enabled === false) {
                rows.push({state: 'failed', label: 'Settings and update metadata', detail: settings.error || settings.data.error || 'Settings status is unavailable.'});
            } else {
                const updates = settings.data.updates || {};
                const checked = Number(updates.checked || 0);
                const age = checked ? Math.max(0, Math.round(Date.now() / 1000 - checked)) : null;
                const releaseState = updates.ok === true ? 'ok' : checked ? 'check' : 'info';
                const releaseDetail = updates.ok === true
                    ? `Last release check succeeded${age === null ? '' : ` ${age}s ago`}.`
                    : checked ? `Last release check reported: ${updates.error || 'an error'}.`
                        : 'No release check has completed yet; use Check for Updates to assess online releases.';
                rows.push({state: releaseState, label: 'Release check', detail: releaseDetail});
                rows.push({state: settings.data.automatic_checks == null ? 'check' : 'ok', label: 'Update configuration', detail: settings.data.automatic_checks == null ? 'Could not read the Bridge update preference.' : `Automatic release checks are ${settings.data.automatic_checks ? 'on' : 'off'}.`});
            }
            if (!runner.ok || runner.data.ok === false) {
                rows.push({state: 'failed', label: 'Scoped runner permission', detail: runner.error || runner.data.error || 'The Ragnar web process could not reach its read-only runner check.'});
            } else {
                rows.push({state: 'ok', label: 'Scoped runner permission', detail: 'The Ragnar web process can call the privileged runner through its scoped interface check.'});
            }
            if (!report.ok) {
                rows.push({state: 'check', label: 'Target Intel report access', detail: report.error || 'The published report could not be read.'});
            } else if (report.data.available) {
                rows.push({state: 'ok', label: 'Target Intel report access', detail: `Published report is readable · ${Number(report.data.target_count || 0)} radios.`});
            } else {
                rows.push({state: 'info', label: 'Target Intel report access', detail: 'No report is published yet. Recon and Settings can still operate normally.'});
            }
            renderDiagnostics(rows);
            if (note) note.textContent = 'Read-only diagnostics complete. No scan or update was started.';
        } catch (error) {
            if (note) note.textContent = error.message || 'Diagnostics could not complete.';
        } finally {
            button.disabled = false;
        }
    }

    async function updateFirmware() {
        const button = $('red-heimdallr-settings-firmware-install');
        const progress = $('red-heimdallr-settings-firmware-progress');
        if (!button || !progress) return;
        button.disabled = true;
        try {
            const previewResponse = await fetch('/api/ulfberht/heimdallr/settings/firmware-preview', {cache: 'no-store'});
            const preview = await previewResponse.json();
            if (!previewResponse.ok || !preview.ok) throw new Error(preview.error || 'Firmware update is not ready.');
            const warning = `The Heimdallr sensor will pause monitoring while firmware is installed. The updater will back up the installed firmware, verify the download and flash, then confirm the sensor reconnects.\n\nDevice: ${preview.device}\nFirmware: ${preview.current} → ${preview.latest}\n\nStart this firmware update?`;
            if (!window.confirm(warning)) return;
            const startResponse = await fetch('/api/ulfberht/heimdallr/settings/firmware-start', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({confirmed: true, expected_version: preview.latest})
            });
            const started = await startResponse.json();
            if (!startResponse.ok || !started.ok) throw new Error(started.error || 'Could not start firmware update.');
            progress.classList.remove('hidden');
            progress.dataset.running = '1';
            const deadline = Date.now() + 8 * 60 * 1000;
            while (Date.now() < deadline) {
                await new Promise(resolve => setTimeout(resolve, 3000));
                const response = await fetch('/api/ulfberht/heimdallr/settings/firmware-status', {cache: 'no-store'});
                const data = await response.json();
                const update = data.update || {};
                const isThisRun = update.what === 'firmware' && Number(update.request_at || 0) === Number(started.request_at);
                if (isThisRun) {
                    const rows = Object.entries(update.steps || {}).map(([name, row]) => `${row.state || 'waiting'} · ${name}: ${row.msg || ''}`);
                    progress.textContent = [update.message || 'Firmware update is running…', ...rows].join('\n');
                    if (['done', 'nothing', 'failed', 'refused', 'rolled_back'].includes(update.state)) {
                        progress.dataset.running = '';
                        await loadSettingsStatus();
                        return;
                    }
                } else if (data.queued) {
                    progress.textContent = 'Firmware update request queued; waiting for the updater…';
                }
            }
            progress.textContent = 'The updater has not reported a final result yet. Check Heimdallr update status before retrying.';
        } catch (error) {
            progress.classList.remove('hidden');
            progress.textContent = error.message || 'Firmware update did not start.';
        } finally {
            delete progress.dataset.running;
            button.disabled = false;
        }
    }

    window.redHeimdallrActionsShowSection = showSection;
    window.redHeimdallrActionsRefresh = () => loadCatalogs(true);
    window.redHeimdallrActionsAddSelected = addSelectedActions;
    window.redHeimdallrActionsBuildTools = buildFromTools;
    window.redHeimdallrActionsLoadPlaybook = loadSelectedPlaybook;
    window.redHeimdallrActionsSave = savePlaybook;
    window.redHeimdallrActionsAiDraft = draftWithAi;
    window.redHeimdallrActionsMode = showActionMode;
    window.redHeimdallrActionsReview = () => {
        const s = currentSelection();
        if (!s.ap) return setMessage('Select a radio in Recon before reviewing this sequence.', 'error');
        if (!steps.length) return setMessage('Add steps before reviewing the sequence.', 'error');
        const scope = s.broadcast ? 'broadcast · all clients' : (s.client || 'client not selected');
        const siblingNote = s.siblings && s.related.length > 1 ? ` · ${s.related.length - 1} sibling radio(s) shown for reference only` : '';
        setMessage(`Review: ${s.ap.bssid} ch ${s.ap.channel ?? '?'} · ${scope}${siblingNote} · ${steps.length} ordered steps. Starting a run remains a separate action in Engagements.`, 'ok');
    };

    document.addEventListener('DOMContentLoaded', () => {
        moveClientCardToIntel();
        installRagnarUpdateGuidance();
        $('red-heimdallr-actions-add')?.addEventListener('click', addSelectedActions);
        $('red-heimdallr-actions-build-tools')?.addEventListener('click', buildFromTools);
        $('red-heimdallr-actions-load-playbook')?.addEventListener('click', loadSelectedPlaybook);
        $('red-heimdallr-actions-save')?.addEventListener('click', savePlaybook);
        $('red-heimdallr-actions-ai')?.addEventListener('click', draftWithAi);
        $('red-heimdallr-actions-review')?.addEventListener('click', window.redHeimdallrActionsReview);
        $('red-heimdallr-actions-refresh')?.addEventListener('click', () => loadCatalogs(true));
        $('red-heimdallr-start-fresh')?.addEventListener('click', startFresh);
        $('red-heimdallr-enrich-unmanaged')?.addEventListener('change', event => saveEnrichmentSetting(event.target.checked));
        $('red-heimdallr-diagnostics-run')?.addEventListener('click', runSetupDiagnostics);
        void loadEnrichmentSetting();
        ['software', 'firmware', 'ragnar'].forEach(key => {
            $(`red-heimdallr-settings-${key}-check`)?.addEventListener('click', requestUpdateCheck);
        });
        $('red-heimdallr-settings-software-install')?.addEventListener('click', updateHeimdallrSoftware);
        $('red-heimdallr-settings-oui-refresh')?.addEventListener('click', refreshIeeeManufacturerList);
        $('red-heimdallr-settings-firmware-install')?.addEventListener('click', updateFirmware);
        $('red-heimdallr-settings-ragnar-install')?.addEventListener('click', updateRagnar);
        $('red-heimdallr-settings-auto')?.addEventListener('change', event => {
            saveAutoUpdateChecks(event.target.checked).catch(error => {
                event.target.checked = !event.target.checked;
                const note = $('red-heimdallr-settings-updated');
                if (note) note.textContent = error.message || 'Could not save the setting.';
            });
        });
        $('red-heimdallr-action-run')?.addEventListener('click', runScopedAction);
        ['red-heimdallr-action-interface', 'red-heimdallr-action-count', 'red-heimdallr-action-dwell', 'red-heimdallr-action-sweep']
            .forEach(id => $(id)?.addEventListener('change', updateRunButton));
        $('red-heimdallr-actions-tab-quick')?.addEventListener('click', () => showActionMode('quick'));
        $('red-heimdallr-actions-tab-sequence')?.addEventListener('click', () => showActionMode('sequence'));
        $('red-heimdallr-actions-filter')?.addEventListener('input', event => {
            const query = event.target.value.trim().toLowerCase();
            document.querySelectorAll('#red-heimdallr-actions-tools [data-action-tool]').forEach(row => {
                row.closest('label').classList.toggle('hidden', !row.dataset.toolFilter.includes(query));
            });
        });
        const originalRender = window._redHeimdallrRenderSelection;
        if (typeof originalRender === 'function' && !originalRender._actionsWrapped) {
            const wrapped = function(...args) {
                const result = originalRender.apply(this, args);
                updateReconActionsButton();
                return result;
            };
            wrapped._actionsWrapped = true;
            window._redHeimdallrRenderSelection = wrapped;
        }
        updateReconActionsButton();
        loadActionInterfaces();
    });

    function installRagnarUpdateGuidance() {
        const updateButton = $('update-btn');
        if (!updateButton || $('red-heimdallr-ragnar-update-guidance')) return;
        const note = document.createElement('p');
        note.id = 'red-heimdallr-ragnar-update-guidance';
        note.className = 'text-xs text-amber-300 mt-2';
        note.textContent = 'Ulfbehrt is installed: update Ragnar from Ragnar Mesh → Heimdallr → Settings → Ragnar card. That updater removes and reapplies the matching Heimdallr patch. Update System here bypasses that process and may remove the Heimdallr patch and tab.';
        updateButton.insertAdjacentElement('afterend', note);
    }

    window.redUlfOpenHeimdallrHistory = function() {
        const bssidInput = $('ulf-bssid');
        const inputBssid = bssidInput ? bssidInput.value.trim().toLowerCase() : '';
        const targetContext = $('ulf-wireless-target-context');
        const contextMatch = targetContext
            ? targetContext.textContent.match(/(?:^|\s)((?:[0-9a-f]{2}:){5}[0-9a-f]{2})(?=\s|$)/i)
            : null;
        const bssid = /^([0-9a-f]{2}:){5}[0-9a-f]{2}$/.test(inputBssid)
            ? inputBssid
            : (contextMatch ? contextMatch[1].toLowerCase() : '');
        if (/^([0-9a-f]{2}:){5}[0-9a-f]{2}$/.test(bssid) && typeof window.redHeimdallrOpenIntelRadio === 'function') {
            window.redHeimdallrOpenIntelRadio(bssid);
            return;
        }
        if (typeof window.showTab === 'function') window.showTab('mesh');
        if (typeof window.showMeshView === 'function') window.showMeshView('heimdallr');
        if (typeof window.redHeimdallrShowSection === 'function') window.redHeimdallrShowSection('intel');
    };

    function updateReconActionsButton() {
        const selection = currentSelection();
        const reconButton = $('red-heimdallr-continue');
        if (reconButton) reconButton.disabled = !selection.ap;
        renderTargetIntelScope(selection);
        updateRunButton();
    }

    window.redHeimdallrOpenActions = () => {
        const selection = currentSelection();
        if (!selection.ap || (!selection.client && !selection.broadcast)) {
            const message = $('red-heimdallr-target-scope');
            if (message) message.textContent = 'Select a client or explicitly choose Broadcast client before opening Actions.';
            return;
        }
        showSection('actions');
        showActionMode('quick');
        renderScope();
        setMessage('Radio and client scope carried forward from Target Intel. Review the scope or open Sequence Builder.', 'ok');
    };
})();
