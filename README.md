# Lead Enrichment Agent

An autonomous company-intelligence pipeline that:

1. Opens a company website with Playwright.
2. Discovers same-domain pages.
3. Prioritizes high-value pages such as About, Team, Contact and Product.
4. Cleans the DOM and extracts evidence.
5. Deterministically extracts emails and LinkedIn profile URLs.
6. Uses either a deterministic mock LLM or an OpenAI-compatible provider.
7. Validates structured output with Pydantic.
8. Computes confidence independently of the LLM.
9. Writes a JSON result to `outputs/output.json`.

## Architecture

```text
Input Domains
     |
     v
Navigation Agent
     |
     v
Playwright Browser
     |
     +--> Homepage
     |      |
     |      +--> Link Discovery --> URL Ranking
     |
     v
DOM Cleaning --> Evidence Extraction
     |                 |
     +--> Emails       |
     +--> LinkedIn     |
                       v
                 LLM Provider
                 /          \
              Mock         OpenAI
                 \          /
                    v
              Pydantic Schema
                    |
                    v
            Confidence Scoring
                    |
                    v
               JSON Output
```

## Requirements

- Python 3.11+
- Chromium supported by Playwright

## Install

Run these commands from the `lead-enrichment-agent` project directory.

### Windows (PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m playwright install chromium
```

### macOS / Linux

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m playwright install chromium
```

## Run without an API key

```bash
python run.py --domains postman.com supabase.com vapi.ai --mock
```

On Windows, use the virtual environment's Python executable:

```powershell
.\.venv\Scripts\python.exe run.py --domains postman.com supabase.com vapi.ai --mock
```

After installation, the `lead-enrichment-agent` command is also available:

```powershell
.\.venv\Scripts\lead-enrichment-agent.exe --domains postman.com supabase.com vapi.ai --mock
```

On macOS/Linux, run it with the virtual environment activated:

```bash
lead-enrichment-agent --domains postman.com supabase.com vapi.ai --mock
```

Or:

```bash
python run.py --input domains.txt --mock
```

The result is written to:

```text
outputs/output.json
```

## Live OpenAI mode

Copy `.env.example` to `.env` and set:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4o-mini
OPENAI_BASE_URL=https://api.openai.com/v1
```

Then:

```bash
python run.py --domains postman.com supabase.com vapi.ai
```

## Tests

```bash
pytest -q
```

## Important design decisions

### Playwright over requests
The target sites may contain JavaScript-rendered content, so a real browser is used rather than assuming the initial HTTP response contains all useful content.

### Targeted crawling
The crawler is intentionally capped at eight pages per domain and ranks About, Team, Leadership, Contact, Product and similar pages above low-value pages.

### Evidence-first extraction
The LLM sees cleaned, bounded website text rather than raw HTML. Website content is treated as untrusted data to reduce prompt-injection risk.

### Deterministic confidence
Confidence is calculated from evidence quantity, field completeness, LLM success and crawl errors rather than trusting an LLM-generated score.

### Mock mode
Mock mode allows reviewers to run and test the entire architecture without an API key.
