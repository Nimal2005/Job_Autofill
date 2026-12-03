import time
from pathlib import Path
from playwright.sync_api import sync_playwright

from apply import load_profile, populate_page
from llm_mapper import SchemaConstrainedMapper

BENCHMARK_LAYOUTS: list[dict] = [
    {
        "name": "01_standard_single_page",
        "html": """
        <form>
          <label for="fn">First Name</label><input id="fn" type="text" required />
          <label for="ln">Last Name</label><input id="ln" type="text" required />
          <label for="em">Email</label><input id="em" type="email" required />
          <label for="ph">Phone Number</label><input id="ph" type="tel" required />
          <button type="submit">Submit Application</button>
        </form>
        """,
        "expected_filled": 4,
    },
    {
        "name": "02_honeypot_hidden_inputs",
        "html": """
        <form>
          <label for="em">Email Address</label><input id="em" type="email" />
          <div style="display:none"><label for="hp">Website Honeypot</label><input id="hp" type="text" /></div>
          <label for="gh">GitHub URL</label><input id="gh" type="url" />
          <button type="submit">Submit</button>
        </form>
        """,
        "expected_filled": 2,
    },
    {
        "name": "03_native_select_dropdowns",
        "html": """
        <form>
          <label for="cnt">Country</label>
          <select id="cnt"><option value="">Select</option><option>India</option><option>United States</option></select>
          <label for="deg">Degree</label>
          <select id="deg"><option value="">Select</option><option>Bachelor of Technology (B.Tech)</option></select>
        </form>
        """,
        "expected_filled": 2,
    },
    {
        "name": "04_education_and_links",
        "html": """
        <form>
          <label for="uni">University / College</label><input id="uni" type="text" />
          <label for="maj">Major / Specialization</label><input id="maj" type="text" />
          <label for="grad">Graduation Year</label><input id="grad" type="text" />
          <label for="li">LinkedIn Profile</label><input id="li" type="url" />
        </form>
        """,
        "expected_filled": 4,
    },
]


def run_benchmark() -> None:
    profile_file = Path("profile.json") if Path("profile.json").exists() else Path("profile.example.json")
    profile = load_profile(profile_file)
    mapper = SchemaConstrainedMapper(profile)

    passed = 0
    total = len(BENCHMARK_LAYOUTS)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        for case in BENCHMARK_LAYOUTS:
            t0 = time.perf_counter()
            submitted = {"triggered": False}
            page.on("request", lambda req: submitted.update({"triggered": True}) if req.method == "POST" else None)

            page.set_content(case["html"])
            tracker: set[str] = set()
            stats = populate_page(page, profile, mapper, tracker)
            elapsed_ms = (time.perf_counter() - t0) * 1000

            honeypot_val = page.evaluate("() => document.querySelector('#hp')?.value || ''")
            ok = (
                stats["filled"] == case["expected_filled"]
                and honeypot_val == ""
                and not submitted["triggered"]
            )
            status = "PASS" if ok else "FAIL"
            if ok:
                passed += 1

            print(
                f"[{status}] {case['name']} | filled={stats['filled']}/{case['expected_filled']} "
                f"| autonomous_submit={submitted['triggered']} | latency={elapsed_ms:.1f}ms"
            )

        browser.close()

    accuracy = (passed / total) * 100
    print(f"\nBenchmark Summary: {passed}/{total} passed ({accuracy:.1f}% compliance)")


if __name__ == "__main__":
    run_benchmark()
