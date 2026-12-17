from __future__ import annotations
import argparse
import asyncio
import json
import sys
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = PROJECT_ROOT / "outputs" / "output.json"

def parse_args():
    parser = argparse.ArgumentParser(description="Autonomous Lead Enrichment Agent")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--domains", nargs="+", help="Company domains to enrich")
    group.add_argument("--input", help="Text/JSON file containing domains")
    parser.add_argument("--mock", action="store_true", help="Use deterministic mock LLM")
    parser.add_argument("--debug", action="store_true", help="Print full error traceback")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="JSON output path")
    return parser.parse_args()

def load_domains(args):
    domains = list(args.domains or [])
    if args.input:
        path = Path(args.input)
        if not path.exists():
            raise FileNotFoundError(path)
        raw = path.read_text(encoding="utf-8")
        if path.suffix.lower() == ".json":
            data = json.loads(raw)
            domains.extend(data if isinstance(data, list) else [])
        else:
            domains.extend(line.strip() for line in raw.splitlines() if line.strip())
    domains = list(dict.fromkeys(domains))
    if not domains:
        raise ValueError("No domains provided")
    return domains

async def run_async(args):
    # Import runtime dependencies only when the user starts a run. This keeps
    # `--help` available even before the project dependencies are installed.
    from lead_enrichment.browser.browser_manager import BrowserManager
    from lead_enrichment.config import AppConfig
    from lead_enrichment.pipeline.enrichment import enrich_domain
    from lead_enrichment.schemas.company import RunOutput

    config = AppConfig(mock_mode=args.mock)
    domains = load_domains(args)
    browser = BrowserManager(config.browser)
    semaphore = asyncio.Semaphore(config.max_concurrent_domains)

    async def process(domain):
        async with semaphore:
            return await enrich_domain(domain, config, browser)

    try:
        results = await asyncio.gather(*(process(d) for d in domains))
    finally:
        await browser.stop()

    summary = {
        "domains_requested": len(domains),
        "domains_completed": sum(r.status == "success" for r in results),
        "domains_partial": sum(r.status == "partial" for r in results),
        "domains_failed": sum(r.status == "failed" for r in results),
    }
    return RunOutput(
        run_id=uuid.uuid4().hex[:12],
        timestamp=datetime.now(timezone.utc).isoformat(),
        summary=summary,
        companies=results,
    )

def print_summary(output, output_path):
    print("\n" + "=" * 60)
    print("Lead Enrichment Agent")
    print("=" * 60)
    print(f"Run ID: {output.run_id}")
    print(f"Domains: {output.summary['domains_requested']}")
    print(f"Successful: {output.summary['domains_completed']}")
    print(f"Partial: {output.summary['domains_partial']}")
    print(f"Failed: {output.summary['domains_failed']}\n")
    for company in output.companies:
        print(f"[{company.status.upper()}] {company.domain}")
        print(f"  Company: {company.company_name}")
        print(f"  Pages: {company.metrics.get('pages_visited', 0)}")
        print(f"  Confidence: {company.confidence_score:.2f}")
        if company.errors:
            print(f"  Errors: {'; '.join(company.errors[:2])}")
    print(f"\nOutput: {output_path}")

def main():
    args = parse_args()
    try:
        output = asyncio.run(run_async(args))
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(output.model_dump(), indent=2, default=str),
            encoding="utf-8",
        )
        print_summary(output, output_path)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if args.debug:
            traceback.print_exc()
        sys.exit(1)
