#!/usr/bin/env python3
"""Install/update the Heimdallr Actions tab and scoped runner into Ragnar.

This updates the Heimdallr page/runtime, adds two narrow Flask routes, and installs
a root-owned JSON runner reachable only through one no-argument sudoers command.
It requires an existing Heimdallr Recon / Target Intel integration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


TAB_MARKER = '                    <button id="red-heimdallr-tab-intel"'
RECON_MARKER = '                <div id="red-heimdallr-section-recon">'
SCRIPT_RE = re.compile(r'(?m)^(\s*<script src="/web/scripts/heimdallr_ulfberht\.js[^\"]*"></script>)\s*$')
ACTION_SCRIPT_RE = re.compile(r'(?m)^\s*<script src="/web/scripts/heimdallr_actions\.js[^\"]*"></script>\s*$')
RUNNER_ROUTE_MARKER = "def _ulf_extras_status():"
ENGAGEMENT_HANDOFF_RE = re.compile(r'<button id="red-heimdallr-continue"[^>]*>[^<]*</button>')
ACTION_SCOPE_RE = re.compile(r'(<div id="red-heimdallr-actions-scope"[^>]*>.*?</div>)', re.DOTALL)

ACTION_TAB = '''                    <button id="red-heimdallr-tab-actions" role="tab" aria-selected="false" onclick="redHeimdallrShowSection('actions')" class="px-3 py-2 rounded-lg bg-slate-700 text-gray-200 hover:bg-slate-600 transition-colors">Actions</button>'''
SETTINGS_TAB = '''                    <button id="red-heimdallr-tab-settings" role="tab" aria-selected="false" onclick="redHeimdallrShowSection('settings')" class="px-3 py-2 rounded-lg bg-slate-700 text-gray-200 hover:bg-slate-600 transition-colors">Settings</button>'''
START_FRESH_PANEL = '''
                    <div class="rounded-xl border border-slate-700 bg-slate-900/40 p-4 mb-4">
                        <div class="flex flex-wrap items-center justify-between gap-3">
                            <div><h3 class="font-semibold">Moved to a new location?</h3><p class="text-xs text-gray-400 mt-1">Clear learned radio, client, PMF, timeline and site-specific inventory mappings, then ask the sensor for a fresh access-point table. Saved engagement reports, trust choices, manual device names and the enrichment opt-in stay.</p></div>
                            <button id="red-heimdallr-start-fresh" type="button" class="bg-slate-700 hover:bg-slate-600 disabled:opacity-50 text-white px-4 py-2 rounded-lg text-sm">Start Fresh</button>
                        </div>
                        <p id="red-heimdallr-start-fresh-status" class="text-xs text-gray-400 mt-2" aria-live="polite"></p>
                    </div>'''
INTEL_CLIENT_SLOT = '''
                    <div id="red-heimdallr-target-clients-slot" class="mb-4">
                        <div class="rounded-xl border border-slate-700 bg-slate-900/50 p-4 mb-3"><b>Selected radio</b><div id="red-heimdallr-target-scope" class="text-sm text-gray-400 mt-1">Choose a radio in Recon first.</div><div class="text-xs text-gray-500 mt-1">Client records are last-observed history; they do not confirm current association.</div></div>
                        <div class="flex justify-end"><button id="red-heimdallr-intel-continue-actions" type="button" onclick="redHeimdallrOpenActions()" disabled class="bg-Ragnar-600 hover:bg-Ragnar-700 disabled:opacity-40 disabled:cursor-not-allowed text-white px-4 py-2 rounded-lg text-sm font-semibold">Continue to Actions →</button></div>
                    </div>'''

LIVE_ACTION_PANEL = '''
                        <div class="rounded-lg border border-amber-700/50 bg-amber-950/15 p-4 mt-4">
                            <h5 class="font-semibold">Directed reconnect check</h5>
                            <p class="text-xs text-gray-400 mt-1">Runs the selected BSSID/client through Heimdallr focus, a finite deauth burst, reconnect observation, and a saved result.</p>
                            <div class="grid sm:grid-cols-3 gap-3 mt-3">
                                <label class="text-xs text-gray-400">Wireless interface<select id="red-heimdallr-action-interface" class="block w-full bg-slate-900 border border-slate-700 rounded px-2 py-2 mt-1"><option value="">Loading interfaces…</option></select></label>
                                <label class="text-xs text-gray-400">Deauth count<input id="red-heimdallr-action-count" type="number" min="1" max="128" value="10" class="block w-full bg-slate-900 border border-slate-700 rounded px-2 py-2 mt-1"></label>
                                <label class="text-xs text-gray-400">Reconnect dwell (seconds)<input id="red-heimdallr-action-dwell" type="number" min="5" max="180" value="30" class="block w-full bg-slate-900 border border-slate-700 rounded px-2 py-2 mt-1"></label>
                            </div>
                            <label class="flex items-center gap-2 text-xs mt-3"><input id="red-heimdallr-action-sweep" type="checkbox" class="accent-blue-500"><span>Briefly sweep other channels after the initial burst</span></label>
                            <div class="flex flex-wrap items-center gap-3 mt-3"><button id="red-heimdallr-action-run" type="button" disabled class="bg-amber-700 hover:bg-amber-600 disabled:opacity-40 disabled:cursor-not-allowed text-white px-4 py-2 rounded-lg text-sm font-semibold">Review and run directed check</button><span id="red-heimdallr-action-run-status" class="text-xs text-gray-400" aria-live="polite"></span></div>
                            <pre id="red-heimdallr-action-run-result" class="hidden whitespace-pre-wrap rounded bg-slate-950 p-3 mt-3 text-xs text-gray-300"></pre>
                            <button id="red-heimdallr-action-run-open-intel" type="button" class="hidden bg-Ragnar-600 hover:bg-Ragnar-700 text-white px-3 py-2 rounded-lg text-xs mt-2">Open this run in Target Intel</button>
                        </div>'''

ACTION_SECTION = '''                <div id="red-heimdallr-section-actions" class="hidden">
                    <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
                        <div><h3 class="text-lg font-semibold">Actions</h3><p class="text-xs text-gray-400 mt-1">Review the selected scope or build an editable sequence from the live Arsenal and Engagement catalogs.</p></div>
                        <button id="red-heimdallr-actions-refresh" type="button" class="bg-slate-700 hover:bg-slate-600 text-white px-3 py-2 rounded-lg text-xs">Refresh catalogs</button>
                    </div>
                    <div class="flex flex-wrap gap-2 mb-4" role="tablist" aria-label="Actions views">
                        <button id="red-heimdallr-actions-tab-quick" type="button" aria-selected="true" class="px-3 py-2 rounded-lg text-sm bg-blue-700 text-white font-semibold">Scope review</button>
                        <button id="red-heimdallr-actions-tab-sequence" type="button" aria-selected="false" class="px-3 py-2 rounded-lg text-sm bg-slate-800 text-gray-300 hover:bg-slate-700">Sequence Builder</button>
                    </div>
                    <div id="red-heimdallr-actions-quick" class="glass rounded-xl p-5">
                        <h4 class="font-semibold">Confirm target scope</h4>
                        <p class="text-xs text-gray-400 mt-1 mb-4">The selected radio remains the run target. Broadcast applies to all clients on that radio. Sibling radios are shown as context only until multi-radio execution is implemented.</p>
                        <div id="red-heimdallr-actions-scope" class="rounded-lg border border-slate-700 bg-slate-900/50 p-4">Choose a radio in Recon.</div>
__LIVE_ACTION_PANEL__
                        <div class="flex flex-wrap gap-2 mt-4">
                            <button id="red-heimdallr-actions-continue" type="button" onclick="redHeimdallrContinue()" disabled class="bg-Ragnar-600 hover:bg-Ragnar-700 disabled:opacity-40 disabled:cursor-not-allowed text-white px-4 py-2 rounded-lg text-sm font-semibold">Continue to Engagements →</button>
                            <button type="button" onclick="redHeimdallrShowSection('recon')" class="bg-slate-700 hover:bg-slate-600 text-white px-4 py-2 rounded-lg text-sm">Change selection</button>
                        </div>
                    </div>
                    <div id="red-heimdallr-actions-sequence" class="hidden">
                        <div class="rounded-lg border border-blue-900 bg-blue-950/30 p-3 text-xs text-blue-100 mb-4"><b>Target scope</b><div id="red-heimdallr-actions-scope-sequence" class="mt-2"></div><p class="border-t border-blue-900 mt-3 pt-2">Client/broadcast values are run context. A wireless step must explicitly use <code>{client}</code> or <code>{broadcast}</code> to consume that scope. Keep IP-scope and wireless steps in separate Playbooks.</p></div>
                        <div class="grid xl:grid-cols-2 gap-4">
                            <div class="glass rounded-xl p-4">
                                <div class="flex items-center justify-between gap-2"><h4 class="font-semibold">Arsenal tools</h4><span id="red-heimdallr-actions-tool-count" class="text-xs text-gray-400">Loading detected tools…</span></div>
                                <input id="red-heimdallr-actions-filter" type="search" placeholder="Filter detected tools" class="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm my-3">
                                <div id="red-heimdallr-actions-tools" class="grid sm:grid-cols-2 gap-2 max-h-80 overflow-y-auto pr-1"><div class="text-sm text-gray-400">Loading Arsenal inventory…</div></div>
                                <div class="flex flex-wrap gap-2 mt-3"><button id="red-heimdallr-actions-build-tools" type="button" class="bg-blue-700 hover:bg-blue-600 text-white px-3 py-2 rounded-lg text-xs font-semibold">Build preview from selected tools</button></div>
                                <div class="border-t border-slate-700 mt-4 pt-3">
                                    <h4 class="font-semibold text-sm">Engagement action types</h4><p class="text-xs text-gray-500 mt-1 mb-2">These are the current playbook step types returned by the Engagement engine.</p>
                                    <div id="red-heimdallr-actions-catalog" class="grid sm:grid-cols-2 gap-2"></div>
                                    <button id="red-heimdallr-actions-add" type="button" class="bg-slate-700 hover:bg-slate-600 text-white px-3 py-2 rounded-lg text-xs mt-3">Add selected action steps →</button>
                                </div>
                                <div class="border-t border-slate-700 mt-4 pt-3">
                                    <h4 class="font-semibold text-sm">Existing Engagement playbooks</h4><p id="red-heimdallr-actions-playbook-list" class="text-xs text-gray-500 mt-1">Loading playbooks…</p>
                                    <div class="flex gap-2 mt-2"><select id="red-heimdallr-actions-playbook" class="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded-lg px-2 py-2 text-xs"><option>Loading playbooks…</option></select><button id="red-heimdallr-actions-load-playbook" type="button" class="bg-slate-700 hover:bg-slate-600 text-white px-3 rounded-lg text-xs">Load copy</button></div>
                                </div>
                            </div>
                            <div class="glass rounded-xl p-4">
                                <div class="flex items-center justify-between gap-2"><h4 class="font-semibold">Sequence editor</h4><span id="red-heimdallr-actions-step-count" class="text-xs text-gray-400">0 steps</span></div>
                                <label for="red-heimdallr-actions-name" class="block text-[10px] uppercase text-gray-500 mt-3">Playbook name</label>
                                <input id="red-heimdallr-actions-name" value="Heimdallr scoped sequence" class="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm mt-1 mb-2">
                                <div id="red-heimdallr-actions-steps" class="max-h-[48vh] overflow-y-auto pr-1"><div class="text-sm text-gray-400 p-3">Add Arsenal tools, Engagement action types, or load a playbook copy.</div></div>
                                <label for="red-heimdallr-actions-ai-instruction" class="block text-[10px] uppercase text-gray-500 mt-3">Optional AI draft instruction</label>
                                <textarea id="red-heimdallr-actions-ai-instruction" rows="2" placeholder="Describe the sequence you want drafted; AI output remains editable." class="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs mt-1"></textarea>
                                <div class="flex flex-wrap gap-2 mt-3"><button id="red-heimdallr-actions-ai" type="button" class="bg-purple-700 hover:bg-purple-600 text-white px-3 py-2 rounded-lg text-xs">Draft with AI</button><button id="red-heimdallr-actions-save" type="button" class="bg-emerald-700 hover:bg-emerald-600 text-white px-3 py-2 rounded-lg text-xs">Save as Playbook</button><button id="red-heimdallr-actions-review" type="button" class="bg-slate-700 hover:bg-slate-600 text-white px-3 py-2 rounded-lg text-xs">Review scope</button></div>
                                <div id="red-heimdallr-actions-ai-prompt-wrap" class="hidden mt-3"><label for="red-heimdallr-actions-ai-prompt" class="block text-xs text-gray-400">Copy this prompt into your configured external AI:</label><textarea id="red-heimdallr-actions-ai-prompt" readonly rows="7" class="w-full bg-slate-950 border border-slate-700 rounded p-2 font-mono text-xs mt-1"></textarea></div>
                                <div id="red-heimdallr-actions-message" class="text-xs text-gray-400 mt-3" aria-live="polite"></div>
                                <p class="text-[10px] text-gray-500 mt-3">Saving adds the Playbook to Engagements; it does not start a run. Review each step's scope and parameters there before running.</p>
                            </div>
                        </div>
                    </div>
                </div>'''

ACTION_SECTION = ACTION_SECTION.replace("__LIVE_ACTION_PANEL__", LIVE_ACTION_PANEL)

SETTINGS_SECTION = '''                <div id="red-heimdallr-section-settings" class="hidden">
                    <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
                        <div><h3 class="text-lg font-semibold">Settings</h3><p class="text-xs text-gray-400 mt-1">Check Heimdallr, sensor firmware, and Ragnar update status for this Ulfberht installation.</p></div>
                        <div class="flex flex-wrap items-center gap-3"><label class="flex items-center gap-2 text-xs text-gray-300"><input id="red-heimdallr-settings-auto" type="checkbox" class="accent-blue-500">Check for updates automatically</label></div>
                    </div>
                    <div class="rounded-xl border border-slate-700 bg-slate-900/40 p-4 mb-4 text-sm text-gray-300">Release checks do not install anything. Heimdallr software updates install the Bridge and matching Heimdallr patch together after readiness checks and confirmation. Sensor firmware and Ragnar updates remain separate actions.</div>
                    <details id="red-heimdallr-diagnostics" class="glass rounded-xl p-4 mb-4"><summary class="cursor-pointer font-semibold">System diagnostics</summary><p class="text-xs text-gray-400 mt-2">Read-only checks for sensor status, version/update metadata, report access, and the scoped runner. No scan or update is started.</p><button id="red-heimdallr-diagnostics-run" type="button" class="bg-slate-700 hover:bg-slate-600 text-white px-3 py-2 rounded-lg text-xs mt-3">Run diagnostics</button><p id="red-heimdallr-diagnostics-note" class="text-xs text-gray-400 mt-2" aria-live="polite">Diagnostics have not been run.</p><div id="red-heimdallr-diagnostics-results" class="grid md:grid-cols-2 gap-2 mt-3"></div></details>
                    <div class="rounded-xl border border-slate-700 bg-slate-900/40 p-4 mb-4"><div class="font-semibold">Client identity enrichment</div><label class="flex items-start gap-2 text-sm mt-2"><input id="red-heimdallr-enrich-unmanaged" type="checkbox" class="accent-blue-500 mt-1"><span>Allow local device-name enrichment on unmanaged networks<span class="block text-xs text-gray-400 mt-1">Uses exact client MAC matches and any inventory sources explicitly mapped to the observed radio. This does not mark a network trusted or change findings and alerts.</span></span></label><p id="red-heimdallr-enrich-status" class="text-xs text-gray-400 mt-2" aria-live="polite">Loading enrichment setting…</p></div>
                    <div class="grid lg:grid-cols-3 gap-4">
                        <article class="glass rounded-xl p-5 flex flex-col"><div class="flex justify-between gap-2"><h4 class="font-semibold">Heimdallr software</h4><span id="red-heimdallr-settings-software-state" class="text-xs text-gray-400">Loading…</span></div><p class="text-xs text-gray-500 mt-3">Bridge and Heimdallr patch</p><div id="red-heimdallr-settings-software-version" class="text-sm mt-1">—</div><button id="red-heimdallr-settings-software-check" type="button" class="w-full bg-blue-700 hover:bg-blue-600 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-xs mt-4">Check for Updates</button><p id="red-heimdallr-settings-software-note" class="text-xs text-gray-400 mt-3">Reading installed status…</p><button id="red-heimdallr-settings-software-install" type="button" class="hidden bg-blue-700 hover:bg-blue-600 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-xs mt-3">Review Heimdallr update…</button><pre id="red-heimdallr-settings-software-progress" class="hidden whitespace-pre-wrap rounded bg-slate-950 p-3 mt-3 text-xs text-gray-300" aria-live="polite"></pre><div class="border-t border-slate-700 mt-4 pt-3"><button id="red-heimdallr-settings-oui-refresh" type="button" class="bg-slate-700 hover:bg-slate-600 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-xs">Refresh IEEE manufacturer list</button><p id="red-heimdallr-settings-oui-note" class="text-xs text-gray-400 mt-2" aria-live="polite">Refresh the local IEEE MA-L, MA-M, and MA-S snapshot. No software is installed.</p></div></article>
                        <article class="glass rounded-xl p-5 flex flex-col"><div class="flex justify-between gap-2"><h4 class="font-semibold">Sensor firmware</h4><span id="red-heimdallr-settings-firmware-state" class="text-xs text-gray-400">Loading…</span></div><p class="text-xs text-gray-500 mt-3">XIAO sensor</p><div id="red-heimdallr-settings-firmware-version" class="text-sm mt-1">—</div><button id="red-heimdallr-settings-firmware-check" type="button" class="w-full bg-blue-700 hover:bg-blue-600 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-xs mt-4">Check for Updates</button><p id="red-heimdallr-settings-firmware-note" class="text-xs text-gray-400 mt-3">Reading installed status…</p><button id="red-heimdallr-settings-firmware-install" type="button" class="hidden bg-blue-700 hover:bg-blue-600 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-xs mt-3">Review firmware update…</button><pre id="red-heimdallr-settings-firmware-progress" class="hidden whitespace-pre-wrap rounded bg-slate-950 p-3 mt-3 text-xs text-gray-300" aria-live="polite"></pre></article>
                        <article class="glass rounded-xl p-5 flex flex-col"><div class="flex justify-between gap-2"><h4 class="font-semibold">Ragnar</h4><span id="red-heimdallr-settings-ragnar-state" class="text-xs text-gray-400">Loading…</span></div><p class="text-xs text-gray-500 mt-3">Ulfbehrt host</p><div id="red-heimdallr-settings-ragnar-version" class="text-sm mt-1">—</div><button id="red-heimdallr-settings-ragnar-check" type="button" class="w-full bg-blue-700 hover:bg-blue-600 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-xs mt-4">Check for Updates</button><p id="red-heimdallr-settings-ragnar-note" class="text-xs text-gray-400 mt-3">Reading installed status…</p><button id="red-heimdallr-settings-ragnar-install" type="button" class="hidden bg-blue-700 hover:bg-blue-600 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-xs mt-3">Review Ragnar update…</button><pre id="red-heimdallr-settings-ragnar-progress" class="hidden whitespace-pre-wrap rounded bg-slate-950 p-3 mt-3 text-xs text-gray-300" aria-live="polite"></pre></article>
                    </div>
                    <p id="red-heimdallr-settings-updated" class="text-xs text-gray-500 mt-4" aria-live="polite"></p>
                </div>'''

ACTION_RUNNER_ROUTES = '''@app.route('/api/ulfberht/heimdallr/action-interfaces', methods=['GET'])
def ulfberht_heimdallr_action_interfaces():
    if not _ulf_enabled():
        return jsonify({"enabled": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "interfaces"})


@app.route('/api/ulfberht/heimdallr/action-preview', methods=['POST'])
def ulfberht_heimdallr_action_preview():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"enabled": False, "error": "Not the Ulfberht edition."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "JSON request required."}), 400
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin action request rejected."}), 403
    payload["op"] = "preview"
    return _ulf_heimdallr_runner_call(payload)


@app.route('/api/ulfberht/heimdallr/action-run', methods=['POST'])
def ulfberht_heimdallr_action_run():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"enabled": False, "error": "Not the Ulfberht edition."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "JSON request required."}), 400
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin action request rejected."}), 403
    payload["op"] = "run"
    return _ulf_heimdallr_runner_call(payload)


def _ulf_heimdallr_runner_call(payload):
    import json
    import subprocess
    try:
        result = subprocess.run(["sudo", "-n", "/usr/local/sbin/ulfberht-heimdallr-runner"],
                                input=json.dumps(payload), text=True, capture_output=True, timeout=240)
        data = json.loads(result.stdout) if result.stdout else {}
        if not isinstance(data, dict):
            data = {"ok": False, "error": "Invalid response from scoped runner."}
        if result.returncode and data.get("ok"):
            data = {"ok": False, "error": "Scoped runner returned an unexpected status."}
        return jsonify(data), (200 if data.get("ok") else 400)
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "Scoped action timed out; check Ragnar and the runner status."}), 504
    except (OSError, ValueError):
        return jsonify({"ok": False, "error": "Scoped action runner is unavailable."}), 503


'''

FRESH_ROUTES = '''@app.route('/api/ulfberht/heimdallr/fresh-status', methods=['GET'])
def ulfberht_heimdallr_fresh_status():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "fresh-status"})


@app.route('/api/ulfberht/heimdallr/fresh-start', methods=['POST'])
def ulfberht_heimdallr_fresh_start():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin Start Fresh request rejected."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"confirmed"} or payload.get("confirmed") is not True:
        return jsonify({"ok": False, "error": "Explicit Start Fresh confirmation is required."}), 400
    return _ulf_heimdallr_runner_call({"op": "fresh-start", "confirmed": True})


'''

INVENTORY_SETTINGS_ROUTES = '''@app.route('/api/ulfberht/heimdallr/inventory-settings', methods=['GET'])
def ulfberht_heimdallr_inventory_settings():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "inventory-settings"})


@app.route('/api/ulfberht/heimdallr/inventory-settings', methods=['POST'])
def ulfberht_heimdallr_inventory_settings_set():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin inventory setting request rejected."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"enrich_unmanaged"} or type(payload.get("enrich_unmanaged")) is not bool:
        return jsonify({"ok": False, "error": "A boolean enrichment setting is required."}), 400
    return _ulf_heimdallr_runner_call({"op": "inventory-settings-set", "enabled": payload["enrich_unmanaged"]})


'''

SETTINGS_ROUTE = '''@app.route('/api/ulfberht/heimdallr/settings-status', methods=['GET'])
def ulfberht_heimdallr_settings_status():
    """Read installed Heimdallr and sensor update metadata for Settings."""
    import json
    from pathlib import Path
    import subprocess
    if not _ulf_enabled():
        return jsonify({"enabled": False, "error": "Not the Ulfberht edition."}), 403
    def read(path):
        try:
            value = json.loads(Path(path).read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}
    status = read("/var/lib/heimdallr/status.json")
    updates = read("/var/lib/heimdallr/updates.json")
    installed = updates.get("installed") if isinstance(updates.get("installed"), dict) else {}
    firmware_ready = updates.get("fw_ready") if isinstance(updates.get("fw_ready"), dict) else None
    bridge_version = status.get("bridge_version") or installed.get("bridge")
    def version_at_least(value, minimum):
        try:
            return tuple(int(part) for part in value.split(".")) >= tuple(int(part) for part in minimum.split("."))
        except (AttributeError, TypeError, ValueError):
            return False
    firmware_service = Path("/etc/systemd/system/heimdallr-update.path").is_file()
    firmware_updater_available = version_at_least(bridge_version, "0.17.0") and firmware_service
    firmware_blockers = []
    if not firmware_updater_available:
        firmware_blockers.append("Firmware update service is not installed or the Bridge is older than 0.17.0.")
    elif firmware_ready is None:
        firmware_blockers.append("Run Check for Updates to refresh the firmware readiness check.")
    elif firmware_ready.get("ok") is not True:
        firmware_blockers.extend(str(item) for item in firmware_ready.get("problems", [])[:5])
    can_update_firmware = firmware_updater_available and bool(firmware_ready and firmware_ready.get("ok") is True)
    config = read("/etc/heimdallr-red/runner.json")
    bridge_config = read("/etc/ragnar/heimdallr.json")
    def head(path):
        if not path:
            return None
        try:
            result = subprocess.run(["git", "-c", "safe.directory=" + path, "-C", path,
                                     "rev-parse", "--short", "HEAD"], capture_output=True,
                                    text=True, timeout=4)
            return result.stdout.strip() if result.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    ragnar_update = updates.get("ragnar") if isinstance(updates.get("ragnar"), dict) else {}
    return jsonify({"enabled": True,
                    "bridge": bridge_version,
                    "firmware": status.get("fw_version") or installed.get("firmware"),
                    "updates": updates,
                    "can_update_firmware": can_update_firmware,
                    "firmware_updater_available": firmware_updater_available,
                    "firmware_ready": firmware_ready or {},
                    "firmware_blockers": firmware_blockers,
                    "red_commit": head(config.get("red_repo")),
                    "ragnar_commit": head(config.get("ragnar_dir")),
                    "ragnar_latest_commit": ragnar_update.get("latest"),
                    "ragnar_update_state": ragnar_update.get("state"),
                    "ragnar_update_error": ragnar_update.get("error"),
                    "ragnar_branch": ragnar_update.get("branch"),
                    "automatic_checks": bridge_config.get("check_updates", True) if bridge_config else None})


@app.route('/api/ulfberht/heimdallr/settings', methods=['POST'])
def ulfberht_heimdallr_settings_update():
    """Change only the automatic-check preference or request a read-only check."""
    import json
    import os
    import tempfile
    import time
    from pathlib import Path
    from flask import request
    if not _ulf_enabled():
        return jsonify({"enabled": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin settings request rejected."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) - {"check_updates", "check_now"}:
        return jsonify({"ok": False, "error": "Invalid settings request."}), 400
    if "check_updates" in payload and not isinstance(payload["check_updates"], bool):
        return jsonify({"ok": False, "error": "Automatic check setting must be true or false."}), 400
    if "check_now" in payload and payload["check_now"] is not True:
        return jsonify({"ok": False, "error": "Invalid check request."}), 400
    path = Path("/etc/ragnar/heimdallr.json")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("bridge config is not an object")
        if "check_updates" in payload:
            config["check_updates"] = payload["check_updates"]
        if payload.get("check_now") is True:
            config["update_check_request"] = {"at": round(time.time())}
        fd, temp_name = tempfile.mkstemp(prefix=".heimdallr-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(config, stream, indent=2)
                stream.write("\\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temp_name, path.stat().st_mode & 0o777)
            os.replace(temp_name, path)
        finally:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
    except (OSError, ValueError, TypeError) as exc:
        return jsonify({"ok": False, "error": "Could not save Heimdallr update settings: " + str(exc)}), 503
    return jsonify({"ok": True, "check_updates": config.get("check_updates", True),
                    "requested_at": (config.get("update_check_request") or {}).get("at")})


@app.route('/api/ulfberht/heimdallr/settings/firmware-preview', methods=['GET'])
def ulfberht_heimdallr_firmware_preview():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "firmware-preview"})


@app.route('/api/ulfberht/heimdallr/settings/firmware-status', methods=['GET'])
def ulfberht_heimdallr_firmware_status():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "firmware-status"})


@app.route('/api/ulfberht/heimdallr/settings/firmware-start', methods=['POST'])
def ulfberht_heimdallr_firmware_start():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin update request rejected."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"confirmed", "expected_version"}:
        return jsonify({"ok": False, "error": "Invalid firmware update request."}), 400
    payload["op"] = "firmware-start"
    return _ulf_heimdallr_runner_call(payload)


'''

SETTINGS_FIRMWARE_ROUTES = '''@app.route('/api/ulfberht/heimdallr/settings/firmware-preview', methods=['GET'])
def ulfberht_heimdallr_firmware_preview():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "firmware-preview"})


@app.route('/api/ulfberht/heimdallr/settings/firmware-status', methods=['GET'])
def ulfberht_heimdallr_firmware_status():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "firmware-status"})


@app.route('/api/ulfberht/heimdallr/settings/firmware-start', methods=['POST'])
def ulfberht_heimdallr_firmware_start():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin update request rejected."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"confirmed", "expected_version"}:
        return jsonify({"ok": False, "error": "Invalid firmware update request."}), 400
    payload["op"] = "firmware-start"
    return _ulf_heimdallr_runner_call(payload)


'''

RAGNAR_UPDATE_ROUTES = '''@app.route('/api/ulfberht/heimdallr/settings/ragnar-preview', methods=['GET'])
def ulfberht_heimdallr_ragnar_preview():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "ragnar-update-preview"})


@app.route('/api/ulfberht/heimdallr/settings/ragnar-status', methods=['GET'])
def ulfberht_heimdallr_ragnar_status():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "ragnar-update-status"})


@app.route('/api/ulfberht/heimdallr/settings/ragnar-start', methods=['POST'])
def ulfberht_heimdallr_ragnar_start():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin Ragnar update request rejected."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"confirmed", "expected_commit"} or payload.get("confirmed") is not True:
        return jsonify({"ok": False, "error": "Explicit Ragnar update confirmation is required."}), 400
    payload["op"] = "ragnar-update-start"
    return _ulf_heimdallr_runner_call(payload)


'''

SOFTWARE_UPDATE_ROUTES = '''@app.route('/api/ulfberht/heimdallr/settings/software-preview', methods=['GET'])
def ulfberht_heimdallr_software_preview():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "software-update-preview"})


@app.route('/api/ulfberht/heimdallr/settings/software-status', methods=['GET'])
def ulfberht_heimdallr_software_status():
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    return _ulf_heimdallr_runner_call({"op": "software-update-status"})


@app.route('/api/ulfberht/heimdallr/settings/oui-refresh', methods=['POST'])
def ulfberht_heimdallr_oui_refresh():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin IEEE-list refresh rejected."}), 403
    payload = request.get_json(silent=True)
    if payload not in ({}, None):
        return jsonify({"ok": False, "error": "IEEE-list refresh takes no options."}), 400
    return _ulf_heimdallr_runner_call({"op": "oui-refresh"})


@app.route('/api/ulfberht/heimdallr/settings/software-start', methods=['POST'])
def ulfberht_heimdallr_software_start():
    from flask import request
    if not _ulf_enabled():
        return jsonify({"ok": False, "error": "Not the Ulfberht edition."}), 403
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return jsonify({"ok": False, "error": "Cross-origin update request rejected."}), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"confirmed", "expected_bridge", "expected_patch"} or payload.get("confirmed") is not True:
        return jsonify({"ok": False, "error": "Explicit Heimdallr software-update confirmation is required."}), 400
    payload["op"] = "software-update-start"
    return _ulf_heimdallr_runner_call(payload)


'''

SETTINGS_BASE_ROUTES = SETTINGS_ROUTE.split(
    "@app.route('/api/ulfberht/heimdallr/settings/firmware-preview', methods=['GET'])", 1)[0]


def backup(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(path.name + ".bak-actions-" + stamp)
    shutil.copy2(path, target)
    return target


def install_privileged_runner(repo_root: Path) -> None:
    """Install a root-owned copy of the small ops package and exact sudo entry."""
    if os.geteuid() != 0:
        raise RuntimeError("run this installer with sudo to install the scoped runner")
    lib_root = Path("/usr/local/lib/ulfberht-heimdallr")
    package_dest = lib_root / "heimdallr_ops"
    package_source = repo_root / "bridge" / "heimdallr_ops"
    if not (package_source / "web_runner.py").is_file():
        raise RuntimeError("bridge/heimdallr_ops/web_runner.py is missing")
    lib_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(package_source, package_dest, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for path in [lib_root, package_dest, *package_dest.rglob("*")]:
        if path.is_dir():
            path.chmod(0o755)
        elif path.is_file():
            path.chmod(0o644)

    wrapper = Path("/usr/local/sbin/ulfberht-heimdallr-runner")
    wrapper.write_text(
        "#!/usr/bin/python3\nimport sys\nsys.path.insert(0, '/usr/local/lib/ulfberht-heimdallr')\n"
        "from heimdallr_ops.web_runner import main\nraise SystemExit(main())\n",
        encoding="utf-8")
    wrapper.chmod(0o755)

    config_dir = Path("/etc/heimdallr-red")
    config_dir.mkdir(parents=True, exist_ok=True)
    config = {"record_dir": str((repo_root / "bridge" / "engagements").resolve()),
              "red_repo": str(repo_root.resolve()), "ragnar_dir": "/home/ragnar/Ragnar"}
    config_file = config_dir / "runner.json"
    config_file.write_text(json.dumps(config) + "\n", encoding="utf-8")
    config_file.chmod(0o644)

    # Select Ulfbehrt's independent Ragnar patch channel in the shared Bridge
    # configuration. Preserve every other Bridge setting and write atomically.
    bridge_config_file = Path("/etc/ragnar/heimdallr.json")
    bridge_config_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        bridge_config = json.loads(bridge_config_file.read_text(encoding="utf-8"))
        if not isinstance(bridge_config, dict):
            raise ValueError("Bridge config must be a JSON object")
    except FileNotFoundError:
        bridge_config = {}
    bridge_config["patch_channel"] = "ulfberht-ragnar"
    bridge_config["patch_catalog_file"] = "/var/lib/heimdallr-red/ulfberht-ragnar-patch.json"
    old_stat = bridge_config_file.stat() if bridge_config_file.exists() else None
    fd, bridge_temp = tempfile.mkstemp(prefix=".heimdallr-ulfberht-", dir=str(bridge_config_file.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(bridge_config, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(bridge_temp, (old_stat.st_mode & 0o777) if old_stat else 0o644)
        if old_stat:
            os.chown(bridge_temp, old_stat.st_uid, old_stat.st_gid)
        os.replace(bridge_temp, bridge_config_file)
    finally:
        try:
            os.unlink(bridge_temp)
        except FileNotFoundError:
            pass

    sudoers = Path("/etc/sudoers.d/ulfberht-heimdallr-action")
    temporary = sudoers.with_suffix(".tmp")
    temporary.write_text("ragnar ALL=(root) NOPASSWD: /usr/local/sbin/ulfberht-heimdallr-runner \"\"\n",
                         encoding="utf-8")
    temporary.chmod(0o440)
    visudo = shutil.which("visudo")
    if not visudo:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("visudo is required to validate the scoped sudoers entry")
    check = subprocess.run([visudo, "-cf", str(temporary)], capture_output=True, text=True)
    if check.returncode:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("sudoers validation failed: " + (check.stderr or check.stdout).strip())
    temporary.replace(sudoers)


def sync_published_patch_catalog(repo_root: Path) -> None:
    """Publish verified releases to the Bridge's Ulfbehrt channel catalog."""
    catalog = json.loads((repo_root / "integration" / "ulfberht-ragnar-patch.json").read_text(encoding="utf-8"))
    if catalog.get("schema") != 1 or catalog.get("channel") != "ulfberht-ragnar":
        raise ValueError("Invalid Ulfbehrt patch catalog")
    root = Path("/var/lib/heimdallr-red")
    patch_dir = root / "patches"
    patch_dir.mkdir(parents=True, exist_ok=True)
    destination = root / "ulfberht-ragnar-patch.json"
    existing = json.loads(destination.read_text(encoding="utf-8")) if destination.exists() else {"releases": []}
    if existing.get("channel", "ulfberht-ragnar") != "ulfberht-ragnar":
        raise ValueError("Existing patch catalog belongs to another channel")
    releases = {row["version"]: row for row in existing.get("releases", []) if isinstance(row, dict) and "version" in row}
    for row in catalog.get("releases", []):
        version, relative, digest = row.get("version"), row.get("patch"), row.get("sha256")
        if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError("Invalid Ulfbehrt patch version")
        if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
            raise ValueError("Invalid Ulfbehrt patch path")
        source = (repo_root / relative).resolve()
        if repo_root.resolve() not in source.parents or not source.is_file():
            raise ValueError("Ulfbehrt patch is missing")
        payload = source.read_bytes()
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError("Ulfbehrt patch checksum mismatch")
        name = "ulfberht-ragnar-" + version + "-" + digest[:8] + ".patch"
        target = patch_dir / name
        if target.exists() and target.read_bytes() != payload:
            raise ValueError("Ulfbehrt patch filename collision")
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=patch_dir, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
            temporary.chmod(0o644)
            temporary.replace(target)
        releases[version] = dict(row, patch="patches/" + name)
    ordered = sorted(releases.values(), key=lambda row: tuple(int(part) for part in row["version"].split(".")))
    if not ordered:
        raise ValueError("Ulfbehrt patch catalog is empty")
    result = dict(catalog, releases=ordered, latest=ordered[-1]["version"])
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(result, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(0o644)
    temporary.replace(destination)


def capture_installed_patch(root: Path, repo_root: Path) -> tuple[str, list[str], dict] | None:
    """Record the clean, applied catalog patch before this installer edits its files."""
    override = Path("/var/lib/heimdallr-red/ulfberht-ragnar-patch.json")
    if override.is_file():
        catalog_path = override
        patch_root = override.parent.resolve()
    else:
        catalog_path = repo_root / "integration" / "ulfberht-ragnar-patch.json"
        # Checked-in catalog paths are rooted at the Heimdallr repository.
        patch_root = repo_root.resolve()
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        head_result = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root),
                                      "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
        if head_result.returncode:
            return None
        head = head_result.stdout.strip()
        candidates = []
        entries = [(row, patch_root) for row in catalog.get("releases", []) if isinstance(row, dict)]
        if override.is_file():
            source_path = repo_root / "integration" / "ulfberht-ragnar-patch.json"
            try:
                source_catalog = json.loads(source_path.read_text(encoding="utf-8"))
                entries.extend((row, repo_root.resolve()) for row in source_catalog.get("releases", [])
                               if isinstance(row, dict))
            except (OSError, ValueError, TypeError):
                pass
        for release, release_root in reversed(entries):
            if release.get("ragnar_commit") != head:
                continue
            rel = Path(release.get("patch", ""))
            if rel.is_absolute() or ".." in rel.parts:
                continue
            patch_path = (release_root / rel).resolve()
            if release_root not in patch_path.parents or not patch_path.is_file():
                continue
            if hashlib.sha256(patch_path.read_bytes()).hexdigest() != release.get("sha256"):
                continue
            check = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "core.fileMode=false",
                                    "-C", str(root), "apply", "--reverse", "--check", str(patch_path)],
                                   capture_output=True, text=True, timeout=20)
            if check.returncode:
                candidates.append((release, patch_path))
                continue
            paths = sorted(set(re.findall(rb"^diff --git a/(\S+) b/", patch_path.read_bytes(), re.MULTILINE)))
            names = [path.decode("utf-8") for path in paths]
            matched_release = dict(release)
            matched_release["_patch_path"] = str(patch_path)
            return head, names, matched_release
        # The installer can have already revised the Heimdallr UI since the last
        # catalog snapshot. Recover only the known integration paths, and only if
        # the expected Ulfbehrt Settings routes and controls are present.
        for release, patch_path in candidates:
            names = sorted(set(path.decode("utf-8") for path in re.findall(
                rb"^diff --git a/(\S+) b/", patch_path.read_bytes(), re.MULTILINE)))
            html = (root / "web" / "index_modern.html")
            script = (root / "web" / "scripts" / "heimdallr_actions.js")
            app = (root / "webapp_modern.py")
            if not (html.is_file() and script.is_file() and app.is_file()):
                continue
            html_text = html.read_text(encoding="utf-8", errors="replace")
            script_text = script.read_text(encoding="utf-8", errors="replace")
            app_text = app.read_text(encoding="utf-8", errors="replace")
            if ('id="red-heimdallr-tab-settings"' not in html_text
                    or 'id="red-heimdallr-settings-software-check"' not in html_text
                    or "/settings/software-preview" not in script_text
                    or "settings/software-preview" not in app_text):
                continue
            recovered = dict(release)
            recovered["_patch_path"] = ""
            return head, names, recovered
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return None
    return None


def refresh_local_patch_catalog(root: Path, repo_root: Path, basis: tuple[str, list[str], dict]) -> str | None:
    """Snapshot only catalogued overlay paths into a local patch release after UI edits."""
    head, paths, old_release = basis
    current = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root),
                              "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
    if current.returncode or current.stdout.strip() != head:
        return None
    index_fd, index_name = tempfile.mkstemp(prefix="ulfberht-patch-index-")
    os.close(index_fd)
    env = dict(os.environ, GIT_INDEX_FILE=index_name)
    try:
        read = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root),
                               "read-tree", "HEAD"], capture_output=True, text=True, timeout=10, env=env)
        if read.returncode:
            return None
        add = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "core.fileMode=false",
                              "-C", str(root), "add", "-N", "--", *paths],
                             capture_output=True, text=True, timeout=20, env=env)
        if add.returncode:
            return None
        diff = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "core.fileMode=false",
                               "-C", str(root), "diff", "--binary", "HEAD", "--", *paths],
                              capture_output=True, timeout=30, env=env)
        if diff.returncode or not diff.stdout:
            return None
        source_catalog_path = repo_root / "integration" / "ulfberht-ragnar-patch.json"
        source_catalog = json.loads(source_catalog_path.read_text(encoding="utf-8"))
        override_root = Path("/var/lib/heimdallr-red")
        patch_dir = override_root / "patches"
        patch_dir.mkdir(parents=True, exist_ok=True)
        override_path = override_root / "ulfberht-ragnar-patch.json"
        existing = json.loads(override_path.read_text(encoding="utf-8")) if override_path.is_file() else None
        merged = {"schema": 1, "channel": "ulfberht-ragnar", "latest": source_catalog.get("latest"),
                  "releases": [], "note": source_catalog.get("note", "")}
        by_version = {}
        for catalog, base in ((source_catalog, repo_root),
                              (existing, override_root) if existing else ({"releases": []}, override_root)):
            for row in catalog.get("releases", []):
                version = row.get("version")
                if not isinstance(version, str):
                    continue
                rel = Path(row.get("patch", ""))
                if rel.is_absolute() or ".." in rel.parts:
                    continue
                source_patch = (base / rel).resolve()
                if base.resolve() not in source_patch.parents or not source_patch.is_file():
                    continue
                payload = source_patch.read_bytes()
                if hashlib.sha256(payload).hexdigest() != row.get("sha256"):
                    continue
                name = "ulfberht-ragnar-" + version + ".patch"
                destination = patch_dir / name
                if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() != row.get("sha256"):
                    name = "ulfberht-ragnar-" + version + "-" + str(row.get("sha256", ""))[:8] + ".patch"
                    destination = patch_dir / name
                if not destination.exists():
                    temp = destination.with_suffix(destination.suffix + ".tmp")
                    temp.write_bytes(payload)
                    os.replace(temp, destination)
                cloned = dict(row)
                cloned["patch"] = "patches/" + name
                cloned["sha256"] = hashlib.sha256(payload).hexdigest()
                by_version[version] = cloned
        versions = sorted(by_version, key=lambda value: tuple(int(part) for part in value.split(".")))
        latest_version = versions[-1] if versions else "0.0.0"
        def write_catalog(latest: str) -> None:
            merged["releases"] = [by_version[item] for item in sorted(
                by_version, key=lambda value: tuple(int(part) for part in value.split(".")))]
            merged["latest"] = latest
            fd, catalog_tmp = tempfile.mkstemp(prefix=".ulfberht-catalog-", dir=str(override_root))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump(merged, stream, indent=2)
                    stream.write("\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(catalog_tmp, 0o644)
                os.replace(catalog_tmp, override_path)
            finally:
                try:
                    os.unlink(catalog_tmp)
                except FileNotFoundError:
                    pass
        for release in by_version.values():
            if release.get("ragnar_commit") != head:
                continue
            release_path = (override_root / release["patch"]).resolve()
            if override_root.resolve() in release_path.parents and release_path.is_file() and diff.stdout == release_path.read_bytes():
                write_catalog(latest_version)
                return None
        old_patch_path = Path(str(old_release.get("_patch_path") or ""))
        if old_patch_path.is_file() and diff.stdout == old_patch_path.read_bytes():
            write_catalog(latest_version)
            return None
        parts = [int(part) for part in latest_version.split(".")]
        if len(parts) != 3:
            return None
        parts[2] += 1
        version = ".".join(str(part) for part in parts)
        patch_name = "ulfberht-ragnar-" + version + ".patch"
        patch_path = patch_dir / patch_name
        temp_patch = patch_path.with_suffix(patch_path.suffix + ".tmp")
        temp_patch.write_bytes(diff.stdout)
        os.replace(temp_patch, patch_path)
        release = {"version": version, "ragnar_commit": head, "patch": "patches/" + patch_name,
                   "sha256": hashlib.sha256(diff.stdout).hexdigest()}
        if isinstance(old_release.get("upstream_changed_paths"), list):
            release["upstream_changed_paths"] = old_release["upstream_changed_paths"]
        by_version[version] = release
        write_catalog(version)
        return version
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return None
    finally:
        try:
            os.unlink(index_name)
        except FileNotFoundError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ragnar", type=Path, default=Path("/home/ragnar/Ragnar"),
                        help="Ragnar checkout (default: /home/ragnar/Ragnar)")
    parser.add_argument("--no-runner-install", action="store_true",
                        help="update a staged Ragnar tree without installing the privileged runner")
    parser.add_argument("--runner-only", action="store_true",
                        help="refresh only the privileged web runner and Bridge patch-channel config")
    args = parser.parse_args()
    root = args.ragnar
    repo_root = Path(__file__).resolve().parents[1]
    if args.runner_only:
        if os.geteuid() != 0:
            print("error: run with sudo to refresh the privileged Ulfbehrt runner", file=sys.stderr)
            return 2
        try:
            install_privileged_runner(repo_root)
            sync_published_patch_catalog(repo_root)
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"error: could not refresh the privileged runner: {exc}", file=sys.stderr)
            return 2
        print("Refreshed the privileged Ulfbehrt runner and selected its shared Bridge patch channel.")
        return 0
    patch_basis = None if args.no_runner_install else capture_installed_patch(root, repo_root)
    html_path = root / "web" / "index_modern.html"
    app_path = root / "webapp_modern.py"
    scripts_dir = root / "web" / "scripts"
    script_source = Path(__file__).with_name("ulfberht-heimdallr-actions.js")
    script_dest = scripts_dir / "heimdallr_actions.js"
    view_script_source = Path(__file__).with_name("ulfberht-heimdallr-view.js")
    view_script_dest = scripts_dir / "heimdallr_ulfberht.js"
    if (not html_path.is_file() or not app_path.is_file() or not scripts_dir.is_dir()
            or not script_source.is_file() or not view_script_source.is_file()):
        print("error: expected Ragnar files or the Actions runtime script are missing", file=sys.stderr)
        return 2
    html = html_path.read_text(encoding="utf-8")
    app = app_path.read_text(encoding="utf-8")
    has_tab = "id=\"red-heimdallr-tab-actions\"" in html
    has_settings_tab = 'id="red-heimdallr-tab-settings"' in html
    has_settings_section = 'id="red-heimdallr-section-settings"' in html
    has_section = "id=\"red-heimdallr-section-actions\"" in html
    has_intel_slot = 'id="red-heimdallr-target-clients-slot"' in html
    if not has_tab and html.count(TAB_MARKER) != 1:
        print("error: expected exactly one Heimdallr Target Intel tab anchor; no files changed", file=sys.stderr)
        return 2
    if not has_section and html.count(RECON_MARKER) != 1:
        print("error: expected exactly one Heimdallr Recon section anchor; no files changed", file=sys.stderr)
        return 2
    if not has_intel_slot and (html.count('id="red-heimdallr-section-intel"') != 1 or len(ENGAGEMENT_HANDOFF_RE.findall(html)) != 1):
        print("error: expected exactly one Target Intel section and Recon handoff button; no files changed", file=sys.stderr)
        return 2
    has_runner_routes = "def ulfberht_heimdallr_action_run():" in app
    if not has_runner_routes and app.count(RUNNER_ROUTE_MARKER) != 1:
        print("error: could not locate the Ulfberht route insertion point; no files changed", file=sys.stderr)
        return 2
    script_matches = list(SCRIPT_RE.finditer(html))
    if not html.__contains__('src="/web/scripts/heimdallr_actions.js') and len(script_matches) != 1:
        print("error: expected exactly one Heimdallr integration script tag; no files changed", file=sys.stderr)
        return 2

    new_html = html
    if not has_tab:
        match = re.search(r'(?m)^\s*<button id="red-heimdallr-tab-intel"[^\n]*$', new_html)
        new_html = new_html[:match.end()] + "\n" + ACTION_TAB + new_html[match.end():]
    if not has_settings_tab:
        action_anchor = re.search(r'(?m)^\s*<button id="red-heimdallr-tab-actions"[^\n]*$', new_html)
        if not action_anchor:
            print("error: could not locate Actions tab for Settings insertion; no files changed", file=sys.stderr)
            return 2
        new_html = new_html[:action_anchor.end()] + "\n" + SETTINGS_TAB + new_html[action_anchor.end():]
    if not has_section:
        new_html = new_html.replace(RECON_MARKER, ACTION_SECTION + "\n" + RECON_MARKER, 1)
    if not has_settings_section:
        new_html = new_html.replace(RECON_MARKER, SETTINGS_SECTION + "\n" + RECON_MARKER, 1)
    elif any(marker not in new_html for marker in (
            'id="red-heimdallr-settings-software-install"',
            'id="red-heimdallr-settings-software-progress"',
            'id="red-heimdallr-settings-firmware-install"',
            'id="red-heimdallr-settings-ragnar-install"',
            'id="red-heimdallr-settings-ragnar-progress"',
            'id="red-heimdallr-enrich-unmanaged"',
            'id="red-heimdallr-diagnostics-run"',
            'Heimdallr software updates install the Bridge and matching Heimdallr patch together')):
        settings_start = new_html.find('<div id="red-heimdallr-section-settings"')
        recon_start = new_html.find(RECON_MARKER, settings_start)
        if settings_start < 0 or recon_start < 0:
            print("error: could not upgrade the existing Settings section; no files changed", file=sys.stderr)
            return 2
        settings_line_start = new_html.rfind("\n", 0, settings_start) + 1
        new_html = (new_html[:settings_line_start] + SETTINGS_SECTION + "\n"
                    + new_html[recon_start:])
    if 'id="red-heimdallr-action-run"' not in new_html:
        scope_matches = list(ACTION_SCOPE_RE.finditer(new_html))
        if len(scope_matches) != 1:
            print("error: could not locate the Actions scope panel; no files changed", file=sys.stderr)
            return 2
        scope_match = scope_matches[0]
        new_html = new_html[:scope_match.end()] + LIVE_ACTION_PANEL + new_html[scope_match.end():]
    if 'id="red-heimdallr-start-fresh"' not in new_html:
        if new_html.count(RECON_MARKER) != 1:
            print("error: could not locate the Recon section for Start Fresh; no files changed", file=sys.stderr)
            return 2
        new_html = new_html.replace(RECON_MARKER, RECON_MARKER + START_FRESH_PANEL, 1)
    # Selection is deliberately staged: radio in Recon, client in Target Intel, action in Actions.
    new_html, count = ENGAGEMENT_HANDOFF_RE.subn(
        '<button id="red-heimdallr-continue" type="button" onclick="redHeimdallrShowSection(\'intel\')" disabled class="bg-Ragnar-600 hover:bg-Ragnar-700 disabled:opacity-40 disabled:cursor-not-allowed text-white px-4 py-2 rounded-lg text-sm font-semibold">Review clients in Target Intel →</button>',
        new_html, count=1)
    if count != 1:
        print("error: could not update the Recon-to-Target-Intel handoff; no files changed", file=sys.stderr)
        return 2
    # Remove the prior direct Recon-to-Actions shortcut if this installer was already run.
    new_html = re.sub(r'\s*<button id="red-heimdallr-continue-actions"[^>]*>[^<]*</button>', '', new_html)
    new_html = new_html.replace(
        '<h3 class="text-lg font-semibold">Target Intel</h3><p class="text-xs text-gray-400 mt-1">Observed history by exact radio. Outcomes describe saved runs and do not predict future results.</p>',
        '<h3 class="text-lg font-semibold">Engagement history</h3><p class="text-xs text-gray-400 mt-1">Saved outcomes by exact radio. Outcomes describe past runs and do not predict future results.</p>')
    nav_open_re = re.compile(
        r'<div\b(?=[^>]*\brole="tablist")(?=[^>]*\baria-label="Heimdallr sections")[^>]*>'
    )
    nav_matches = list(nav_open_re.finditer(new_html))
    if len(nav_matches) != 1:
        print("error: could not locate the Heimdallr tab bar; no files changed", file=sys.stderr)
        return 2
    nav_match = nav_matches[0]
    nav_tag, nav_count = re.subn(
        r'\bclass="[^"]*"', 'class="flex flex-wrap items-center gap-2 mb-4"',
        nav_match.group(0), count=1)
    if nav_count != 1:
        print("error: Heimdallr tab bar has no class attribute; no files changed", file=sys.stderr)
        return 2
    new_html = new_html[:nav_match.start()] + nav_tag + new_html[nav_match.end():]
    for tab_name in ("recon", "intel", "actions", "settings"):
        tab_pattern = re.compile(
            r'<button\b(?=[^>]*\bid="red-heimdallr-tab-' + tab_name + r'")'
            r'(?=[^>]*\baria-selected="(?:true|false)")[^>]*>'
        )
        tab_matches = list(tab_pattern.finditer(new_html))
        if len(tab_matches) != 1:
            print(f"error: could not style the Heimdallr {tab_name} tab; no files changed", file=sys.stderr)
            return 2
        tab_match = tab_matches[0]
        selected = re.search(r'\baria-selected="(true|false)"', tab_match.group(0))
        classes = ("px-3 py-2 rounded-lg bg-sky-600 text-white font-semibold transition-colors" if selected.group(1) == "true"
                   else "px-3 py-2 rounded-lg bg-slate-700 text-gray-200 hover:bg-slate-600 transition-colors")
        tab_tag, tab_count = re.subn(r'\bclass="[^"]*"', 'class="' + classes + '"',
                                     tab_match.group(0), count=1)
        if tab_count != 1:
            print(f"error: Heimdallr {tab_name} tab has no class attribute; no files changed", file=sys.stderr)
            return 2
        new_html = new_html[:tab_match.start()] + tab_tag + new_html[tab_match.end():]
    if not has_intel_slot:
        marker = '<div id="red-heimdallr-section-intel" class="hidden">'
        if new_html.count(marker) != 1:
            print("error: could not locate the Target Intel content section; no files changed", file=sys.stderr)
            return 2
        new_html = new_html.replace(marker, marker + INTEL_CLIENT_SLOT, 1)
    new_html = re.sub(
        r'''onclick="redHeimdallrShowSection\('(recon|intel|actions|settings)'\)"''',
        lambda match: f'''onclick="redHeimdallrActionsShowSection('{match.group(1)}')"''',
        new_html,
    )
    if ACTION_SCRIPT_RE.search(new_html):
        new_html = ACTION_SCRIPT_RE.sub('                    <script src="/web/scripts/heimdallr_actions.js?v=targetintel-layout-v4"></script>', new_html, count=1)
    else:
        match = SCRIPT_RE.search(new_html)
        indent = re.match(r"\s*", match.group(1)).group(0)
        script_tag = f'{indent}<script src="/web/scripts/heimdallr_actions.js?v=targetintel-layout-v4"></script>'
        new_html = new_html[:match.end()] + "\n" + script_tag + new_html[match.end():]

    if SCRIPT_RE.search(new_html):
        new_html = SCRIPT_RE.sub('                    <script src="/web/scripts/heimdallr_ulfberht.js?v=targetintel-browser-v2"></script>', new_html, count=1)

    if 'id="ulf-heimdallr-history"' not in new_html:
        report_anchor = re.search(r'(?m)^\s*<a id="ulf-report-dl"[^>]*>Download \.md</a>\s*$', new_html)
        if not report_anchor:
            print("error: could not locate the Ragnar Engagements report controls; no files changed", file=sys.stderr)
            return 2
        new_html = new_html[:report_anchor.end()] + "\n                        <button id=\"ulf-heimdallr-history\" type=\"button\" onclick=\"window.redUlfOpenHeimdallrHistory && window.redUlfOpenHeimdallrHistory()\" class=\"bg-slate-700 hover:bg-slate-600 px-3 py-1.5 rounded text-xs\">Open Heimdallr Target Intel</button>" + new_html[report_anchor.end():]

    new_app = app
    if not has_runner_routes:
        new_app = new_app.replace(RUNNER_ROUTE_MARKER, ACTION_RUNNER_ROUTES + RUNNER_ROUTE_MARKER, 1)
    if "def ulfberht_heimdallr_fresh_status():" not in new_app:
        new_app = new_app.replace(RUNNER_ROUTE_MARKER, FRESH_ROUTES + RUNNER_ROUTE_MARKER, 1)
    if "def ulfberht_heimdallr_inventory_settings():" not in new_app:
        new_app = new_app.replace(RUNNER_ROUTE_MARKER, INVENTORY_SETTINGS_ROUTES + RUNNER_ROUTE_MARKER, 1)
    status_route_anchor = "@app.route('/api/ulfberht/heimdallr/settings-status', methods=['GET'])"
    if status_route_anchor in new_app:
        route_start = new_app.find(status_route_anchor)
        firmware_anchor = "@app.route('/api/ulfberht/heimdallr/settings/firmware-preview', methods=['GET'])"
        route_end = new_app.find(firmware_anchor, route_start)
        if route_end < 0:
            route_end = new_app.find(RUNNER_ROUTE_MARKER, route_start)
        if route_end < 0:
            print("error: could not upgrade the Settings API routes; no files changed", file=sys.stderr)
            return 2
        new_app = new_app[:route_start] + SETTINGS_BASE_ROUTES + "\n\n" + new_app[route_end:]
    else:
        new_app = new_app.replace(RUNNER_ROUTE_MARKER, SETTINGS_BASE_ROUTES + RUNNER_ROUTE_MARKER, 1)
    if "def ulfberht_heimdallr_firmware_preview():" not in new_app:
        new_app = new_app.replace(RUNNER_ROUTE_MARKER, SETTINGS_FIRMWARE_ROUTES + RUNNER_ROUTE_MARKER, 1)
    if "def ulfberht_heimdallr_ragnar_preview():" not in new_app:
        new_app = new_app.replace(RUNNER_ROUTE_MARKER, RAGNAR_UPDATE_ROUTES + RUNNER_ROUTE_MARKER, 1)
    if "def ulfberht_heimdallr_software_preview():" not in new_app:
        new_app = new_app.replace(RUNNER_ROUTE_MARKER, SOFTWARE_UPDATE_ROUTES + RUNNER_ROUTE_MARKER, 1)

    new_script = script_source.read_bytes()
    old_script = script_dest.read_bytes() if script_dest.exists() else None
    new_view_script = view_script_source.read_bytes()
    old_view_script = view_script_dest.read_bytes() if view_script_dest.exists() else None
    html_changed = new_html != html
    app_changed = new_app != app
    script_changed = old_script != new_script
    view_script_changed = old_view_script != new_view_script
    if not html_changed and not app_changed and not script_changed and not view_script_changed:
        if not args.no_runner_install:
            try:
                install_privileged_runner(repo_root)
            except (OSError, RuntimeError) as exc:
                print(f"error: could not refresh the scoped runner: {exc}", file=sys.stderr)
                return 2
            if patch_basis:
                local_version = refresh_local_patch_catalog(root, repo_root, patch_basis)
                if local_version:
                    print(f"Refreshed the local Ulfbehrt patch catalog at version {local_version}.")
        print("Heimdallr Actions UI is current; refreshed the privileged runner package.")
        return 0

    backups = []
    if html_changed:
        backups.append(backup(html_path))
    if app_changed:
        backups.append(backup(app_path))
    if script_changed and old_script is not None:
        backups.append(backup(script_dest))
    if view_script_changed and old_view_script is not None:
        backups.append(backup(view_script_dest))
    if not args.no_runner_install:
        try:
            install_privileged_runner(repo_root)
        except (OSError, RuntimeError) as exc:
            print(f"error: could not install the scoped runner: {exc}", file=sys.stderr)
            return 2
    scripts_dir.mkdir(parents=True, exist_ok=True)
    if html_changed:
        html_path.write_text(new_html, encoding="utf-8")
    if app_changed:
        app_path.write_text(new_app, encoding="utf-8")
    if script_changed:
        script_dest.write_bytes(new_script)
    if view_script_changed:
        view_script_dest.write_bytes(new_view_script)
    if patch_basis:
        local_version = refresh_local_patch_catalog(root, repo_root, patch_basis)
        if local_version:
            print(f"Refreshed the local Ulfbehrt patch catalog at version {local_version}.")
    elif not args.no_runner_install:
        print("Note: the applied Ulfbehrt patch did not pass its catalog reverse-check; patch catalog was not changed.")
    for path in backups:
        print(f"backup: {path}")
    print("Installed Heimdallr Actions markup, scoped runner routes, and live catalogs.")
    print("Restart Ragnar to serve the new tab. No wireless action was started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
