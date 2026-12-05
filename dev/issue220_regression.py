#!/usr/bin/env python3
"""Exercise travel-gas persistence through the real Dive Profiles UI."""
import sys

from playwright.sync_api import sync_playwright

from playwright_boot import APP_URL, ROOT, wait_app_engines
from test_http import serve_root

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.audit.suite_emit import case_row, finish_suite

CASES = (
    ("ISSUE220-AIR-ONLY", "New air-only preset"),
    ("ISSUE220-TRAVEL-ENABLED", "New preset with travel gas"),
    ("ISSUE220-EXPLICIT-OFF", "Old preset with explicit false and a misleading summary"),
    ("ISSUE220-LEGACY-FALLBACK", "Legacy preset with no flag and a travel mix"),
    ("ISSUE220-STALE-SCHEDULE", "Removed travel gas with an old schedule still displayed"),
)


def main():
    outcomes = []
    with serve_root(ROOT, port=0) as url, sync_playwright() as p:
        browser = p.chromium.launch()
        for idx, (case_id, case) in enumerate(CASES):
            with browser.new_context(viewport={"width": 1280, "height": 900}) as context:
                page = context.new_page()
                page.set_default_timeout(10000)
                page.goto(url + APP_URL, wait_until="domcontentloaded")
                wait_app_engines(page, timeout=20000)
                page.locator("#navBtnBuh").click()
                page.evaluate("""() => {
                    for (const id of ['dg1Mix', 'dg2Mix'])
                        document.getElementById(id).value = 'none';
                }""")
                editor = page.locator("#tecPresetsHeaderBtn")
                modal = page.locator("#profilePresetModal")

                def open_presets():
                    editor.click()

                def save(name):
                    open_presets()
                    page.once("dialog", lambda dialog: dialog.accept(name))
                    modal.locator("#newProfilePresetBtn").click()
                    return page.evaluate("getProfilePresets().at(-1)")

                def load(index=0, already_open=False):
                    if not already_open:
                        open_presets()
                    modal.get_by_role("button", name="Load", exact=True).nth(index).click()

                def travel_state():
                    return page.evaluate("""() => {
                        const {params} = buildZhlScheduleParamsFromDom(20, 20, 20);
                        return {
                            active: document.getElementById('travelGasCard').dataset.active === 'true',
                            mix: params.travelInfo?.fO2 ?? null,
                            included: params.decoGases.some(gas => gas.isTravelGas),
                        };
                    }""")

                try:
                    if idx == 0:
                        saved = save(case)
                        # Close the document, not just the dialog, before loading.
                        page.reload(wait_until="domcontentloaded")
                        wait_app_engines(page, timeout=20000)
                        page.locator("#navBtnBuh").click()
                        load()
                        actual = travel_state()
                        assert (saved["travelActive"], saved["summary"], actual) == (
                            False, "air", {"active": False, "mix": None, "included": False}
                        ), (saved["travelActive"], saved["summary"], actual)
                    elif idx == 1:
                        page.locator("#decoGas").select_option("ean36")
                        page.locator("#addTravelGasBtn").click()
                        page.locator("#travelGasMix").select_option("ean32")
                        saved = save(case)
                        modal.get_by_role("button", name="Close").click()
                        page.locator("#travelGasCard button[title='Remove travel gas']").click()
                        load()
                        actual = travel_state()
                        assert saved["travelActive"] is True and saved["summary"] == "ean36 + T:ean32"
                        assert actual == {"active": True, "mix": 0.32, "included": True}, actual
                    elif idx in (2, 3):
                        with_flag = idx == 2
                        page.evaluate("""withFlag => {
                            const preset = {
                                schemaVersion: 2, migrationStatus: 'confirmed', name: 'Older',
                                depthM: 20, bt: 20, plannerMode: 'tec', unitsAtSave: 'metric',
                                gases: {decoGas: 'air', travelGasMix: 'air', dg1Mix: 'none', dg2Mix: 'none'},
                                summary: 'air + T:air',
                            };
                            if (withFlag) preset.travelActive = false;
                            localStorage.setItem(LSP_PROFILE_PRESETS_KEY, JSON.stringify([preset]));
                        }""", with_flag)
                        if with_flag:
                            page.locator("#addTravelGasBtn").click()
                        open_presets()
                        listed_summary = modal.locator("#profilePresetList").inner_text()
                        assert ("T:air" in listed_summary) == (not with_flag), listed_summary
                        load(already_open=True)
                        actual = travel_state()
                        expected = {"active": not with_flag,
                                    "mix": None if with_flag else 0.21,
                                    "included": not with_flag}
                        assert actual == expected, (actual, expected)
                    else:
                        page.locator("#addTravelGasBtn").click()
                        page.locator("#travelGasCard button[title='Remove travel gas']").click()
                        # Model a still-rendered output row independently of current inputs.
                        page.evaluate("""() => {
                            document.getElementById('decoTableBody').innerHTML =
                                '<tr data-phase="descent"><td data-label="Depth">0→20m</td>' +
                                '<td data-label="Mix"><span style="color:#ff9f43">Air</span></td></tr>';
                            if (!getTravelGasFromTable()) throw Error('missing stale result fixture');
                        }""")
                        saved = save(case)
                        load(already_open=True)
                        actual = travel_state()
                        assert (saved["travelActive"], saved["summary"], actual) == (
                            False, "air", {"active": False, "mix": None, "included": False}
                        ), (saved["travelActive"], saved["summary"], actual)
                        assert page.evaluate("getTravelGasExport()?.gas != null"), "lost export fallback"
                except AssertionError as error:
                    print(f"FAIL: {case}: {error}")
                    outcomes.append(case_row(case_id, False, str(error)))
                else:
                    print(f"PASS: {case}")
                    outcomes.append(case_row(case_id, True))
        browser.close()
    finish_suite(ROOT, outcomes, 0 if all(row["status"] == "PASS" for row in outcomes) else 1)


if __name__ == "__main__":
    main()
