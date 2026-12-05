#!/usr/bin/env python3
"""Exercise travel-gas persistence through the real Dive Profiles UI."""
from playwright.sync_api import sync_playwright

from playwright_boot import APP_URL, ROOT, wait_app_engines
from test_http import serve_root

CASES = (
    "New air-only preset",
    "New preset with travel gas",
    "Old preset with explicit false and a misleading summary",
    "Legacy preset with no flag and a travel mix",
    "Removed travel gas with an old schedule still displayed",
)


def main():
    outcomes = []
    with serve_root(ROOT, port=0) as url, sync_playwright() as p:
        browser = p.chromium.launch()
        for case in CASES:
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
                    if case == CASES[0]:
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
                    elif case == CASES[1]:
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
                    elif case in CASES[2:4]:
                        with_flag = case == CASES[2]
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
                        load()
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
                    outcomes.append(False)
                else:
                    print(f"PASS: {case}")
                    outcomes.append(True)
        browser.close()
    return 0 if all(outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
