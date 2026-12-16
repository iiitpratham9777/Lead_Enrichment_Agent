from __future__ import annotations
import asyncio
import time
from urllib.parse import urlparse
from lead_enrichment.agents.navigator import NavigationAgent
from lead_enrichment.browser.browser_manager import BrowserManager
from lead_enrichment.browser.page_loader import load_page
from lead_enrichment.config import AppConfig
from lead_enrichment.crawler.link_discovery import discover_links
from lead_enrichment.crawler.page_ranker import rank_urls
from lead_enrichment.extraction.contact_extractor import extract_emails, extract_linkedin_urls
from lead_enrichment.extraction.dom_cleaner import clean_html, extract_meaningful_text
from lead_enrichment.llm.base import LLMProvider
from lead_enrichment.llm.mock_provider import MockLLMProvider
from lead_enrichment.llm.openai_provider import OpenAIProvider
from lead_enrichment.observability.logging import get_logger
from lead_enrichment.schemas.company import CompanyResult, Evidence
from lead_enrichment.scoring.confidence import compute_confidence

logger = get_logger(__name__)

def normalize_domain(raw: str) -> str:
    value = raw.strip().lower()
    if "://" not in value:
        value = "https://" + value
    parsed = urlparse(value)
    domain = parsed.netloc or parsed.path.split("/")[0]
    domain = domain.split(":")[0].removeprefix("www.")
    if not domain or "." not in domain:
        raise ValueError(f"Invalid domain: {raw}")
    return domain

def get_llm_provider(config: AppConfig) -> LLMProvider:
    if config.mock_mode or config.llm.provider == "mock":
        return MockLLMProvider()
    if config.llm.provider != "openai":
        raise ValueError(f"Unsupported LLM_PROVIDER: {config.llm.provider}")
    return OpenAIProvider(config.llm)

async def _collect_page(page, url, config, evidence, all_emails, all_linkedin):
    result = await load_page(page, url, config.browser.timeout_ms)
    if not result.success:
        return result, None
    soup = clean_html(result.html or "")
    text = extract_meaningful_text(soup)
    if text:
        all_emails.update(extract_emails(text))
        all_linkedin.update(extract_linkedin_urls(result.html or ""))
        evidence.append(Evidence(
            source_url=result.final_url or url,
            page_title=(soup.title.get_text(strip=True) if soup.title else ""),
            section="main",
            text=text[:5000],
            evidence_type="page_content",
        ))
    return result, text

async def enrich_domain(domain: str, config: AppConfig, browser: BrowserManager) -> CompanyResult:
    start = time.monotonic()
    errors: list[str] = []
    evidence: list[Evidence] = []
    emails: set[str] = set()
    linkedins: set[str] = set()
    pages_visited = 0

    try:
        domain = normalize_domain(domain)
    except ValueError as exc:
        return CompanyResult(domain=domain, status="failed", errors=[str(exc)])

    llm = get_llm_provider(config)
    agent = NavigationAgent(
        domain=domain,
        max_pages=config.browser.max_pages_per_domain,
        max_errors=config.browser.max_domain_errors,
    )

    async with browser.new_page() as page:
        homepage_urls = [f"https://{domain}", f"http://{domain}"]
        homepage_result = None

        for homepage_url in homepage_urls:
            homepage_result, _ = await _collect_page(
                page, homepage_url, config, evidence, emails, linkedins
            )
            pages_visited += 1
            if homepage_result.success:
                agent.record_visit(homepage_result.final_url or homepage_url)
                break

        if not homepage_result or not homepage_result.success:
            errors.append(
                f"Homepage failed: {homepage_result.error if homepage_result else 'unknown error'}"
            )
        else:
            base_url = homepage_result.final_url or f"https://{domain}"
            links = discover_links(homepage_result.html or "", base_url, domain)
            ranked = rank_urls(
                links,
                max_pages=max(0, config.browser.max_pages_per_domain - pages_visited),
            )

            for url in ranked:
                if pages_visited >= config.browser.max_pages_per_domain or agent.should_stop():
                    break
                await asyncio.sleep(config.browser.rate_limit_delay_s)
                result, _ = await _collect_page(
                    page, url, config, evidence, emails, linkedins
                )
                pages_visited += 1
                if result.success:
                    agent.record_visit(result.final_url or url)
                else:
                    agent.record_error()
                    errors.append(f"Page failed {url}: {result.error}")

    combined = "\n\n".join(
        f"[Source: {e.source_url}]\n{e.text}" for e in evidence
    )
    max_chars = config.llm.max_context_tokens * 4
    combined = combined[:max_chars]

    llm_response = None
    parsed = None
    if combined.strip():
        try:
            llm_response, parsed = await llm.extract_lead(domain, combined, "")
        except Exception as exc:
            errors.append(f"LLM failed: {str(exc)[:250]}")

    contact_points = parsed.contact_points if parsed and parsed.contact_points else []
    if not contact_points:
        contact_points = [
            {"email": email, "type": "general", "source_url": f"https://{domain}"}
            for email in sorted(emails)[:5]
        ]

    leadership = parsed.leadership if parsed else []
    company_name = parsed.company_name if parsed else domain.split(".")[0].replace("-", " ").title()
    overview = parsed.overview if parsed else ""
    target_audience = parsed.target_audience if parsed else None

    confidence, reason = compute_confidence(
        evidence_count=len(evidence),
        pages_visited=pages_visited,
        has_overview=bool(overview),
        has_contact=bool(contact_points),
        has_leadership=bool(leadership),
        llm_succeeded=parsed is not None,
        error_count=len(errors),
    )

    if not evidence:
        status = "failed"
    elif errors:
        status = "partial"
    else:
        status = "success"

    latency_ms = int((time.monotonic() - start) * 1000)
    tokens = llm_response.total_tokens if llm_response else 0
    cost = 0.0
    if llm_response:
        cost = (
            llm_response.prompt_tokens * config.cost.input_cost_per_1m / 1_000_000
            + llm_response.completion_tokens * config.cost.output_cost_per_1m / 1_000_000
        )

    return CompanyResult(
        domain=domain,
        status=status,
        company_name=company_name,
        overview=overview,
        target_audience=target_audience,
        contact_points=contact_points,
        leadership=leadership,
        confidence_score=confidence,
        confidence_reason=reason,
        sources=[e.source_url for e in evidence],
        metrics={
            "pages_visited": pages_visited,
            "llm_calls": 1 if llm_response else 0,
            "latency_ms": latency_ms,
            "estimated_tokens": tokens,
            "estimated_cost_usd": round(cost, 6),
            "linkedin_profiles_found": len(linkedins),
        },
        errors=errors,
    )
