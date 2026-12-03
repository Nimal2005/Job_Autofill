# JobAutoFill — Human-in-the-Loop Multi-Step Form Agent

A modular **Python** and **Playwright** browser automation agent paired with an interactive web cockpit (`index.html`) that automates multi-page job application workflows while enforcing a mandatory **human-in-the-loop pause gate** before final submission.

---

## System Architecture Flowchart

```mermaid
flowchart TD
    A([Start: Target Application URL + profile.json]) --> B[Launch Playwright Chromium Session]
    B --> C[Observe Live DOM & Extract Visible Inputs]
    C --> D{Filter Hidden / Honeypot Fields<br/>offsetParent === null?}
    D -- Hidden / Disabled --> E[Ignore & Isolate Field]
    D -- Visible & Active --> F{Already in Session<br/>filled_tracker?}
    F -- Yes --> G[Skip Duplicate Entry]
    F -- No --> H{Deterministic Keyword<br/>Match in profile.json?}
    H -- Match Found --> I[Populate Field / Select Option / Upload Resume]
    H -- Ambiguous / Open-Ended --> J[SchemaConstrainedMapper<br/>LLM JSON Inference + Pydantic Validation]
    J --> K{Confidence >= 0.75 &<br/>Valid Schema?}
    K -- Yes --> I
    K -- No --> L[Flag Field for Manual Human Review]
    I --> M[Save Step Checkpoint to runs/execution_log.json]
    L --> M
    M --> N{Next / Continue Button<br/>Visible on Page?}
    N -- Yes --> O[Click Next & Wait for Network Idle]
    O --> C
    N -- No / Final Review Screen --> P[[HUMAN-IN-THE-LOOP SAFETY GATE<br/>Pause Before Final Submit]]
    P --> Q([User Reviews & Submits Manually])
```

---

## Core Engineering Highlights

1. **Observe–Reason–Act Control Loop (`apply.py`):**
   - Inspects live DOM elements while filtering out invisible and honeypot inputs (`offsetParent === null`).
   - Resolves standard fields deterministically via canonical profile rules (`profile.json`) and routes ambiguous labels to a schema-constrained LLM mapper (`llm_mapper.py`) validated with **Pydantic**.
   - Supports multi-step wizards, native `<select>` elements, custom `<div>`-based dropdowns, and resume PDF uploads.
2. **Two-Tier Memory & State:**
   - **Persistent Checkpoints (`runs/execution_log.json`):** Append-only step outcomes and failure screenshots saved on disk so multi-page runs recover cleanly.
   - **Session DOM Tracker:** Tracks populated field IDs per page step so retries never overwrite valid inputs.
3. **Safety Guardrail:**
   - Never clicks final submission buttons automatically; pauses execution at the review screen for explicit human verification.
4. **Regression & Evaluation Harness (`eval_harness.py`):**
   - Benchmarks field-mapping accuracy, honeypot isolation, latency, and zero-autonomous-submit compliance across synthetic portal layouts.
5. **Interactive Web Cockpit (`index.html`):**
   - Lightweight front-end dashboard and workflow simulator for demonstrating the agent architecture directly in the browser.

---

## Project Structure

```text
job-autofill-agent/
├── README.md              # Architecture flowchart, setup & GitHub guide
├── index.html             # Interactive web cockpit & workflow simulator
├── requirements.txt       # Python dependencies (Playwright, Pydantic, OpenAI)
├── .gitignore             # Excludes private profile.json, .env, PDFs, and run logs
├── profile.example.json   # Safe template for candidate profile configuration
├── apply.py               # Main Playwright observe-reason-act browser agent
├── llm_mapper.py          # Pydantic schema-constrained LLM field mapper
├── eval_harness.py        # Local regression & compliance benchmark suite
└── assets/
    └── .gitkeep           # Place local resume PDF here (ignored by Git)
```

---

## Local Setup & Usage

```bash
# 1. Clone the repository
git clone https://github.com/Nimal2005/job-autofill-agent.git
cd job-autofill-agent

# 2. Create a virtual environment & install dependencies
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

# 3. Create your private local profile (ignored by .gitignore)
copy profile.example.json profile.json

# 4. Run the regression evaluation harness
python eval_harness.py

# 5. Run the agent on a target application URL
python apply.py --url "https://example.com/careers/apply"
```

---

## Push to GitHub

```powershell
git init
git add .
git commit -m "Initial commit: JobAutoFill human-in-the-loop browser agent, eval harness, and web cockpit"
git branch -M main
git remote add origin https://github.com/Nimal2005/job-autofill-agent.git
git push -u origin main
```
