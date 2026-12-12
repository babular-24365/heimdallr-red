#!/usr/bin/env python3
"""Install/update the Heimdallr Actions tab into a Ragnar checkout.

This edits only web/index_modern.html and installs the companion browser script.
It requires an existing Heimdallr Recon / Target Intel integration. It writes a
timestamped backup before changing either target file.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys


TAB_MARKER = '                    <button id="red-heimdallr-tab-intel"'
RECON_MARKER = '                <div id="red-heimdallr-section-recon">'
SCRIPT_RE = re.compile(r'(?m)^(\s*<script src="/web/scripts/heimdallr_ulfberht\.js[^\"]*"></script>)\s*$')
ACTION_SCRIPT_RE = re.compile(r'(?m)^\s*<script src="/web/scripts/heimdallr_actions\.js[^\"]*"></script>\s*$')
ENGAGEMENT_HANDOFF_RE = re.compile(r'<button id="red-heimdallr-continue"[^>]*>[^<]*</button>')

ACTION_TAB = '''                    <button id="red-heimdallr-tab-actions" role="tab" aria-selected="false" onclick="redHeimdallrShowSection('actions')" class="px-4 py-2 border-b-2 border-transparent text-gray-400 hover:text-white">Actions</button>'''
INTEL_CLIENT_SLOT = '''
                    <div id="red-heimdallr-target-clients-slot" class="mb-4">
                        <div class="rounded-xl border border-slate-700 bg-slate-900/50 p-4 mb-3"><b>Selected radio</b><div id="red-heimdallr-target-scope" class="text-sm text-gray-400 mt-1">Choose a radio in Recon first.</div><div class="text-xs text-gray-500 mt-1">Client records are last-observed history; they do not confirm current association.</div></div>
                        <div class="flex justify-end"><button id="red-heimdallr-intel-continue-actions" type="button" onclick="redHeimdallrOpenActions()" disabled class="bg-Ragnar-600 hover:bg-Ragnar-700 disabled:opacity-40 disabled:cursor-not-allowed text-white px-4 py-2 rounded-lg text-sm font-semibold">Continue to Actions →</button></div>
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


def backup(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(path.name + ".bak-actions-" + stamp)
    shutil.copy2(path, target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ragnar", type=Path, default=Path("/home/ragnar/Ragnar"),
                        help="Ragnar checkout (default: /home/ragnar/Ragnar)")
    args = parser.parse_args()
    root = args.ragnar
    html_path = root / "web" / "index_modern.html"
    scripts_dir = root / "web" / "scripts"
    script_source = Path(__file__).with_name("ulfberht-heimdallr-actions.js")
    script_dest = scripts_dir / "heimdallr_actions.js"
    if not html_path.is_file() or not scripts_dir.is_dir() or not script_source.is_file():
        print("error: expected Ragnar files or the Actions runtime script are missing", file=sys.stderr)
        return 2
    html = html_path.read_text(encoding="utf-8")
    has_tab = "id=\"red-heimdallr-tab-actions\"" in html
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
    script_matches = list(SCRIPT_RE.finditer(html))
    if not html.__contains__('src="/web/scripts/heimdallr_actions.js') and len(script_matches) != 1:
        print("error: expected exactly one Heimdallr integration script tag; no files changed", file=sys.stderr)
        return 2

    new_html = html
    if not has_tab:
        match = re.search(r'(?m)^\s*<button id="red-heimdallr-tab-intel"[^\n]*$', new_html)
        new_html = new_html[:match.end()] + "\n" + ACTION_TAB + new_html[match.end():]
    if not has_section:
        new_html = new_html.replace(RECON_MARKER, ACTION_SECTION + "\n" + RECON_MARKER, 1)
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
    if not has_intel_slot:
        marker = '<div id="red-heimdallr-section-intel" class="hidden">'
        if new_html.count(marker) != 1:
            print("error: could not locate the Target Intel content section; no files changed", file=sys.stderr)
            return 2
        new_html = new_html.replace(marker, marker + INTEL_CLIENT_SLOT, 1)
    if ACTION_SCRIPT_RE.search(new_html):
        new_html = ACTION_SCRIPT_RE.sub('                    <script src="/web/scripts/heimdallr_actions.js?v=20261211-staged-target-flow"></script>', new_html, count=1)
    else:
        match = SCRIPT_RE.search(new_html)
        indent = re.match(r"\s*", match.group(1)).group(0)
        script_tag = f'{indent}<script src="/web/scripts/heimdallr_actions.js?v=20261211-staged-target-flow"></script>'
        new_html = new_html[:match.end()] + "\n" + script_tag + new_html[match.end():]

    new_script = script_source.read_bytes()
    old_script = script_dest.read_bytes() if script_dest.exists() else None
    html_changed = new_html != html
    script_changed = old_script != new_script
    if not html_changed and not script_changed:
        print("Heimdallr Actions tab is already current; no changes needed.")
        return 0

    backups = []
    if html_changed:
        backups.append(backup(html_path))
    if script_changed and old_script is not None:
        backups.append(backup(script_dest))
    scripts_dir.mkdir(parents=True, exist_ok=True)
    if html_changed:
        html_path.write_text(new_html, encoding="utf-8")
    if script_changed:
        script_dest.write_bytes(new_script)
    for path in backups:
        print(f"backup: {path}")
    print("Installed Heimdallr Actions markup and live Arsenal/Engagement catalog loader.")
    print("Restart Ragnar to serve the new tab. No wireless action was started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
