import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from playwright.sync_api import Page, sync_playwright

from llm_mapper import SchemaConstrainedMapper

load_dotenv()

RUNS_DIR = Path("runs")
RUNS_DIR.mkdir(exist_ok=True)
CHECKPOINT_FILE = RUNS_DIR / "execution_log.json"


KEYWORD_RULES: list[tuple[list[str], tuple[str, ...]]] = [
    (["first name", "given name"], ("personal", "first_name")),
    (["last name", "family name", "surname"], ("personal", "last_name")),
    (["full name", "your name"], ("personal", "full_name")),
    (["email", "e-mail"], ("personal", "email")),
    (["phone", "mobile", "contact number"], ("personal", "phone")),
    (["city", "location"], ("personal", "city")),
    (["state", "province"], ("personal", "state")),
    (["country"], ("personal", "country")),
    (["postal", "zip"], ("personal", "postal_code")),
    (["linkedin"], ("links", "linkedin")),
    (["github", "git"], ("links", "github")),
    (["portfolio", "website"], ("links", "portfolio")),
    (["university", "college", "school", "institution"], ("education", "university")),
    (["degree"], ("education", "degree")),
    (["major", "branch", "specialization", "field of study"], ("education", "major")),
    (["graduation", "grad year", "passing year"], ("education", "graduation_year")),
    (["cgpa", "gpa"], ("education", "cgpa")),
    (["sponsorship", "visa"], ("preferences", "requires_sponsorship")),
    (["notice period", "availability"], ("preferences", "notice_period")),
    (["expected", "salary", "ctc", "compensation"], ("preferences", "expected_ctc_lpa")),
]


def load_profile(profile_path: Path) -> dict[str, Any]:
    if not profile_path.exists():
        print(f"[ERROR] Profile not found at {profile_path}. Copy profile.example.json to profile.json first.")
        sys.exit(1)
    with profile_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def get_nested_value(data: dict[str, Any], path: tuple[str, ...]) -> str | None:
    cur: Any = data
    for key in path:
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return None
    return str(cur) if cur is not None else None


def append_checkpoint(record: dict[str, Any]) -> None:
    history: list[dict[str, Any]] = []
    if CHECKPOINT_FILE.exists():
        try:
            history = json.loads(CHECKPOINT_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            history = []
    history.append(record)
    CHECKPOINT_FILE.write_text(json.dumps(history, indent=2), encoding="utf-8")


def deterministic_lookup(label: str, profile: dict[str, Any]) -> str | None:
    norm = re.sub(r"\s+", " ", label.strip().lower())
    for keywords, path in KEYWORD_RULES:
        if any(kw in norm for kw in keywords):
            return get_nested_value(profile, path)
    return None


def extract_visible_fields(page: Page) -> list[dict[str, Any]]:
    return page.evaluate(
        """() => {
            const isVisible = (el) => {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
                if (el.type !== 'file' && el.offsetParent === null) return false;
                return true;
            };

            const resolveLabel = (el) => {
                if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
                if (el.id) {
                    const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                    if (lbl && lbl.innerText.trim()) return lbl.innerText.trim();
                }
                const parentLabel = el.closest('label');
                if (parentLabel && parentLabel.innerText.trim()) return parentLabel.innerText.trim();
                const container = el.closest('div, li, section, fieldset');
                if (container) {
                    const candidate = container.querySelector('label, legend, span, p');
                    if (candidate && candidate.innerText.trim().length < 140) return candidate.innerText.trim();
                }
                return el.placeholder || el.name || el.id || '';
            };

            const elements = Array.from(document.querySelectorAll('input, textarea, select, [role="combobox"]'));
            return elements
                .filter(el => !el.disabled && !el.readOnly && isVisible(el))
                .map((el, idx) => {
                    const tag = el.tagName.toLowerCase();
                    const type = (el.getAttribute('type') || (el.getAttribute('role') === 'combobox' ? 'custom-select' : tag)).toLowerCase();
                    const options = tag === 'select'
                        ? Array.from(el.options).map(o => o.text.trim()).filter(Boolean)
                        : [];
                    return {
                        index: idx,
                        tag,
                        type,
                        id: el.id || '',
                        name: el.name || '',
                        label: resolveLabel(el),
                        currentValue: el.value || '',
                        options
                    };
                });
        }"""
    )


def select_custom_dropdown(page: Page, locator, target_value: str) -> bool:
    try:
        locator.click(timeout=2500)
        page.wait_for_timeout(350)
        page.keyboard.type(target_value, delay=35)
        page.wait_for_timeout(500)
        option = page.locator(f'[role="option"]:has-text("{target_value}")').first
        if option.is_visible(timeout=1500):
            option.click()
            return True
        page.keyboard.press("Enter")
        return True
    except Exception:
        return False


def populate_page(
    page: Page,
    profile: dict[str, Any],
    mapper: SchemaConstrainedMapper,
    filled_tracker: set[str],
) -> dict[str, Any]:
    fields = extract_visible_fields(page)
    stats = {"filled": 0, "skipped": 0, "flagged_for_review": []}

    visible_locators = page.locator('input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [role="combobox"]')

    for field in fields:
        field_key = f"{field['id']}|{field['name']}|{field['label']}"
        if field_key in filled_tracker:
            continue

        label = field["label"]
        ftype = field["type"]

        if ftype == "file" and ("resume" in label.lower() or "cv" in label.lower() or not label):
            resume_path = Path(profile.get("resume_path", "")).resolve()
            if resume_path.exists():
                file_input = page.locator('input[type="file"]').first
                file_input.set_input_files(str(resume_path))
                filled_tracker.add(field_key)
                stats["filled"] += 1
                print(f"  [+] Uploaded resume: {resume_path.name}")
            continue

        if ftype in {"hidden", "submit", "button", "checkbox", "radio"}:
            continue

        value = deterministic_lookup(label, profile)

        if not value and label:
            llm_res = mapper.resolve_field(label=label, field_type=ftype, options=field["options"] or None)
            if llm_res.value and llm_res.confidence >= 0.75 and not llm_res.needs_human_review:
                value = llm_res.value
            else:
                stats["flagged_for_review"].append(label)
                stats["skipped"] += 1
                continue

        if not value:
            stats["skipped"] += 1
            continue

        try:
            selector = f"#{field['id']}" if field["id"] else (f"[name='{field['name']}']" if field["name"] else None)
            target = page.locator(selector).first if selector else visible_locators.nth(field["index"])

            if field["tag"] == "select":
                matched = next((opt for opt in field["options"] if value.lower() in opt.lower()), None)
                if matched:
                    target.select_option(label=matched)
                    filled_tracker.add(field_key)
                    stats["filled"] += 1
                    print(f"  [+] Selected '{matched}' for '{label}'")
            elif ftype == "custom-select":
                if select_custom_dropdown(page, target, value):
                    filled_tracker.add(field_key)
                    stats["filled"] += 1
                    print(f"  [+] Custom-selected '{value}' for '{label}'")
            else:
                target.fill(value)
                filled_tracker.add(field_key)
                stats["filled"] += 1
                print(f"  [+] Filled '{label}' -> '{value}'")
        except Exception as exc:
            stats["flagged_for_review"].append(f"{label} (error: {exc})")

    return stats


def capture_failure_snapshot(page: Page, step_idx: int) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    snap_path = RUNS_DIR / f"snapshot_step{step_idx}_{ts}.png"
    page.screenshot(path=str(snap_path), full_page=True)
    return str(snap_path)


def run_agent(url: str, profile_path: Path, headless: bool = False) -> None:
    profile = load_profile(profile_path)
    mapper = SchemaConstrainedMapper(profile)
    filled_tracker: set[str] = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        page = context.new_page()

        print(f"[*] Navigating to {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_load_state("networkidle", timeout=10000)

        step = 1
        while True:
            print(f"\n[Step {step}] Observing DOM at {page.url}")
            stats = populate_page(page, profile, mapper, filled_tracker)

            checkpoint = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "url": page.url,
                "step": step,
                "filled_count": stats["filled"],
                "skipped_count": stats["skipped"],
                "flagged_for_review": stats["flagged_for_review"],
            }
            append_checkpoint(checkpoint)

            if stats["flagged_for_review"]:
                print(f"  [!] Flagged for human review: {stats['flagged_for_review']}")

            next_btn = page.locator(
                'button:has-text("Next"), button:has-text("Continue"), button:has-text("Save and Continue")'
            ).first

            try:
                if next_btn.is_visible(timeout=1500):
                    btn_text = next_btn.inner_text().strip()
                    print(f"  [>] Advancing wizard via '{btn_text}'...")
                    next_btn.click()
                    page.wait_for_timeout(1200)
                    page.wait_for_load_state("networkidle", timeout=8000)
                    step += 1
                    continue
            except Exception:
                snap = capture_failure_snapshot(page, step)
                print(f"  [!] Step transition stalled. Saved failure snapshot: {snap}")

            print("\n============================================================")
            print("[HUMAN-IN-THE-LOOP GATE] Agent paused before final submission.")
            print("Review all populated fields in the browser window.")
            print("============================================================")
            input("Press ENTER in this terminal after reviewing/submitting to close browser...")
            break

        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="JobAutoFill: Human-in-the-Loop Form Agent")
    parser.add_argument("--url", required=True, help="Target job application URL")
    parser.add_argument("--profile", default="profile.json", help="Path to candidate profile JSON")
    parser.add_argument("--headless", action="store_true", help="Run Chromium in headless mode")
    args = parser.parse_args()

    run_agent(url=args.url, profile_path=Path(args.profile), headless=args.headless)
