from __future__ import annotations

import json
import re

from grant_workspace.config import ORG_PROFILE
from grant_workspace.corpus import load_corpus, rank_corpus_chunks
from grant_workspace.models import (
    CorpusChunk,
    GrantOpportunity,
    ProposalDraft,
    ProposalSectionDraft,
)


# These are matched against multi-line blocks, not single lines, so the anchors
# need MULTILINE. Without it, "^" only matches the start of the whole block and
# an imperative verb on the second line of a "Heading:\nDescribe ..." block is
# invisible, which causes the following section to be silently absorbed into the
# previous one.
QUESTION_PATTERNS = [
    re.compile(r"^\d+[\.\)]\s+", re.MULTILINE),
    re.compile(r"^[\-\*\u2022]\s+", re.MULTILINE),
    re.compile(
        r"^(please|describe|explain|provide|outline|summarize)\b",
        re.IGNORECASE | re.MULTILINE,
    ),
    re.compile(r".+\?$", re.MULTILINE),
]

QUESTION_TYPE_KEYWORDS = {
    "mission": ("mission", "vision", "organizational background", "who are you", "history"),
    "need": ("need", "problem", "challenge", "barrier", "why now", "community need"),
    "implementation": ("implementation", "activities", "program", "approach", "deliver", "timeline"),
    "partnerships": ("partnership", "partner", "collaborat", "stakeholder"),
    "impact": ("impact", "outcomes", "results", "measurable", "evaluation", "metrics"),
    "budget": ("budget", "cost", "financial", "funding request", "use of funds"),
    "sustainability": ("sustain", "long-term", "continue", "scale", "future"),
    "equity": ("equity", "underserved", "girls", "women", "access", "inclusion"),
}


def _excerpt(text: str, length: int = 320) -> str:
    if len(text) <= length:
        return text
    return text[: length - 3].rstrip() + "..."


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _guess_section_title(prompt: str, fallback_index: int) -> str:
    cleaned = _normalize(prompt)
    title = cleaned.split("?", 1)[0].split(":", 1)[0].strip()
    title = re.sub(r"^\d+[\.\)]\s*", "", title)
    title = re.sub(r"^[\-\*\u2022]\s*", "", title)
    words = title.split()
    # Single-word headings are common and meaningful ("Budget", "Timeline",
    # "Sustainability"), so accept them rather than falling back to "Section N".
    # The length floor keeps stray fragments out.
    if 1 <= len(words) <= 10 and len(title) >= 3:
        return " ".join(words).rstrip(".")
    return f"Section {fallback_index}"


def _is_question_like(line: str) -> bool:
    return any(pattern.search(line) for pattern in QUESTION_PATTERNS)


def _clean_prompt_line(line: str) -> str:
    line = re.sub(r"^\d+[\.\)]\s*", "", line.strip())
    line = re.sub(r"^[\-\*\u2022]\s*", "", line)
    return line.strip()


def _split_prompt_blocks(base_text: str) -> list[str]:
    normalized = base_text.replace("\r\n", "\n")
    paragraph_blocks = [block.strip() for block in re.split(r"\n\s*\n", normalized) if block.strip()]
    if len(paragraph_blocks) > 1:
        return paragraph_blocks
    return [line.strip() for line in normalized.splitlines() if line.strip()]


def _classify_question_type(text: str) -> str:
    lowered = text.lower()
    best_type = "general"
    best_hits = 0
    for question_type, keywords in QUESTION_TYPE_KEYWORDS.items():
        hits = sum(1 for keyword in keywords if keyword in lowered)
        if hits > best_hits:
            best_type = question_type
            best_hits = hits
    return best_type


def _question_focus_hint(question_type: str, funding_goal: str) -> str:
    org = ORG_PROFILE["organization_name"]
    if question_type == "mission":
        return f"Center {org}'s origin, mission, credibility, and core model."
    if question_type == "need":
        return (
            "Explain the community problem clearly and tie it to the barriers "
            f"in {ORG_PROFILE['domain_label']}."
        )
    if question_type == "implementation":
        return f"Spell out how {org} will deliver the work, who it serves, and how execution will happen."
    if question_type == "partnerships":
        return "Highlight delivery partners, community relationships, and trust on the ground."
    if question_type == "impact":
        return "Lead with measurable outcomes, evaluation methods, and prior results."
    if question_type == "budget":
        return "Show a practical use of funds and why the request is proportionate to outcomes."
    if question_type == "sustainability":
        return "Describe how the work continues, scales, or strengthens long-term capacity."
    if question_type == "equity":
        return f"Emphasize who is underserved, why access gaps matter, and how {org} reduces inequity."
    return (
        "Answer the prompt directly and keep the section tied to "
        f"{funding_goal or ORG_PROFILE['domain_label']} with concrete evidence."
    )


def _assemble_section_prompt(header: str, body_lines: list[str]) -> str:
    prompt_parts = [_clean_prompt_line(header)] if header else []
    prompt_parts.extend(_clean_prompt_line(line) for line in body_lines if line.strip())
    return _normalize(" ".join(part for part in prompt_parts if part))


def parse_grant_prompt_sections(
    grant: GrantOpportunity,
    prompt_text: str = "",
) -> list[dict[str, str]]:
    base_text = prompt_text.strip()
    if not base_text:
        return []

    sections: list[dict[str, str]] = []
    blocks = _split_prompt_blocks(base_text)
    current_header = ""
    current_body: list[str] = []

    def flush_block() -> None:
        nonlocal current_header, current_body
        prompt = _assemble_section_prompt(current_header, current_body)
        if prompt:
            title = _guess_section_title(prompt, len(sections) + 1)
            sections.append(
                {
                    "title": title,
                    "prompt": prompt,
                    "question_type": _classify_question_type(prompt),
                }
            )
        current_header = ""
        current_body = []

    for block in blocks:
        stripped = block.strip()
        looks_like_header = stripped.endswith(":") and len(stripped.split()) <= 12
        question_like = _is_question_like(stripped)

        if looks_like_header:
            flush_block()
            current_header = stripped.rstrip(":")
            continue

        if question_like:
            flush_block()
            current_header = stripped
            continue

        if current_header:
            current_body.append(stripped)
        else:
            prompt = _assemble_section_prompt("", [stripped])
            if prompt:
                sections.append(
                    {
                        "title": _guess_section_title(prompt, len(sections) + 1),
                        "prompt": prompt,
                        "question_type": _classify_question_type(prompt),
                    }
                )

    flush_block()

    if len(sections) >= 2:
        return sections

    sentence_candidates = [
        sentence.strip()
        for sentence in re.split(r"(?<=[\.\?])\s+", _normalize(base_text))
        if len(sentence.strip()) > 35
    ]
    derived_sections: list[dict[str, str]] = []
    for sentence in sentence_candidates:
        derived_sections.append(
            {
                "title": _guess_section_title(sentence, len(derived_sections) + 1),
                "prompt": sentence,
                "question_type": _classify_question_type(sentence),
            }
        )
    return derived_sections


_PROMPT_DISCOVERY_SYSTEM = (
    "You are an expert grant-writing analyst. You read a grant opportunity's metadata "
    "and (when available) the funder's grant detail page, and you produce the COMPLETE "
    "list of application prompts/questions an applicant must answer. You "
    "always respond with strict JSON matching the requested schema — no prose, no "
    "markdown fences, no commentary."
)


def _force_json(raw: str) -> object | None:
    """Tolerant JSON extractor — accepts markdown-fenced or noisy LLM output."""
    if not raw:
        return None
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        pass
    for opener, closer in (("[", "]"), ("{", "}")):
        start = raw.find(opener)
        end = raw.rfind(closer)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(raw[start : end + 1])
            except Exception:
                continue
    return None


def discover_application_prompts(
    grant: GrantOpportunity,
    funding_goal: str,
    llm_config: dict | None,
) -> list[dict[str, str]]:
    """Use the LLM to extract the FULL set of application questions for a grant.

    First tries to pull literal questions from the grant's known content
    (raw_text + summary) and, when reachable, the live source URL. If literal
    prompts aren't visible, the agent infers the standard set a reasonable
    funder of this type/size would ask. Returns an unbounded list of
    {title, prompt, question_type} dicts in application order.
    """
    if not llm_config:
        return []
    if not (llm_config.get("api_key") or llm_config.get("provider") == "Ollama (Local)"):
        return []

    detail_html = ""
    try:
        from grant_workspace.search import _lightly_clean_html, build_session

        if grant.source_url and grant.source_url.startswith(("http://", "https://")):
            session = build_session()
            response = session.get(grant.source_url, timeout=20)
            if response.ok:
                detail_html = _lightly_clean_html(response.text, base_url=grant.source_url, max_chars=10000)
    except Exception:
        detail_html = ""

    payload = {
        "grant_title": grant.title,
        "grant_summary": grant.summary,
        "grant_eligibility": grant.eligibility,
        "grant_funding_amount": grant.funding_amount,
        "grant_deadline": grant.deadline,
        "grant_source_url": grant.source_url,
        "grant_raw_text_excerpt": (grant.raw_text or "")[:4000],
        "funding_goal": funding_goal,
        "applicant_org": ORG_PROFILE["organization_name"],
        "applicant_mission": ORG_PROFILE["mission"],
        "detail_page_html_excerpt": detail_html,
    }

    user_prompt = (
        "Produce the COMPLETE list of application prompts/questions this grant requires "
        "the applicant to answer.\n\n"
        "Rules:\n"
        " 1. PREFER LITERAL prompts: if the source text or detail page contains explicit "
        "application questions/sections (numbered, bulleted, headed by 'Please describe…', "
        "ending in '?', etc.), extract every one of them verbatim.\n"
        " 2. If literal prompts are not visible, INFER the full standard question set a "
        "funder of this size, type, and stated purpose would ask. Use your judgment to "
        "match the rigor expected for the funding amount and eligibility.\n"
        " 3. Cover the full application — typically including: organization background "
        "& mission, statement of need, target population, program design / activities, "
        "implementation plan & timeline, partnerships, monitoring & evaluation, expected "
        "impact / outcomes, budget & use of funds, sustainability, and any funder-specific "
        "asks (DEI, theory of change, prior grants, etc.).\n"
        " 4. Do NOT artificially cap the number of prompts. Return as many as the "
        "application requires — typically 6-15.\n"
        " 5. Return prompts in application order.\n"
        " 6. STRICT JSON only.\n\n"
        "Schema:\n"
        '{ "prompts": [ { "title": str (3-7 word section heading), '
        '"prompt": str (the actual question to answer, written as the funder would phrase it), '
        '"question_type": "mission"|"need"|"implementation"|"partnerships"|"impact"|"budget"|"sustainability"|"equity"|"general", '
        '"source": "literal"|"inferred" } ] }\n\n'
        "INPUT:\n" + json.dumps(payload, ensure_ascii=False)
    )

    try:
        from grant_workspace.llm import call_llm

        raw = call_llm(_PROMPT_DISCOVERY_SYSTEM, user_prompt, {**llm_config, "temperature": 0.0})
    except Exception:
        return []

    parsed = _force_json(raw or "")
    if not isinstance(parsed, dict):
        return []
    items = parsed.get("prompts") or []
    if not isinstance(items, list):
        return []

    out: list[dict[str, str]] = []
    seen_prompts: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        prompt = _normalize(str(item.get("prompt") or ""))
        if not prompt or len(prompt) < 8:
            continue
        prompt_key = prompt.lower()
        if prompt_key in seen_prompts:
            continue
        seen_prompts.add(prompt_key)

        title = _normalize(str(item.get("title") or "")) or _guess_section_title(prompt, len(out) + 1)
        qtype = str(item.get("question_type") or "general").strip().lower()
        if qtype not in QUESTION_TYPE_KEYWORDS and qtype != "general":
            qtype = _classify_question_type(prompt)
        source_marker = str(item.get("source") or "inferred").strip().lower()

        out.append(
            {
                "title": title[:80],
                "prompt": prompt,
                "question_type": qtype,
                "source": source_marker if source_marker in ("literal", "inferred") else "inferred",
            }
        )
    return out


def _fallback_sections(grant: GrantOpportunity, funding_goal: str) -> list[dict[str, str]]:
    return [
        {
            "title": "Need and Mission Fit",
            "prompt": (
                f"Explain why {grant.title} is aligned with "
                f"{funding_goal or ORG_PROFILE['domain_label']} and how "
                f"{ORG_PROFILE['organization_name']} addresses the need."
            ),
            "question_type": "need",
        },
        {
            "title": "Programs and Implementation",
            "prompt": (
                "Describe the relevant programs, delivery model, partnerships, and implementation approach."
            ),
            "question_type": "implementation",
        },
        {
            "title": "Impact and Evidence",
            "prompt": (
                "Provide measurable outcomes, organizational credibility, and evidence of prior impact."
            ),
            "question_type": "impact",
        },
    ]


def _collect_chunk_bullets(evidence_chunks: list[CorpusChunk], limit: int = 3) -> list[str]:
    bullets: list[str] = []
    seen: set[str] = set()
    for chunk in evidence_chunks:
        key = f"{chunk.source_file}:{chunk.section_title}:{chunk.page_start}:{chunk.page_end}"
        if key in seen:
            continue
        seen.add(key)
        bullets.append(
            f"{chunk.section_title} in {chunk.source_file} (pp. {chunk.page_start}-{chunk.page_end}) "
            f"shows: {_excerpt(chunk.text, 190)}"
        )
        if len(bullets) >= limit:
            break
    return bullets


def _make_section_draft_text(
    grant: GrantOpportunity,
    section_title: str,
    prompt: str,
    question_type: str,
    funding_goal: str,
    evidence_chunks: list[CorpusChunk],
) -> str:
    opening = (
        f"For {section_title.lower()}, {ORG_PROFILE['organization_name']} should frame its "
        f"response around {grant.title} by directly addressing: {prompt} "
        f"{_question_focus_hint(question_type, funding_goal)}"
    )
    support_lines: list[str] = []
    seen_sources: set[str] = set()
    for chunk in evidence_chunks[:3]:
        source_key = f"{chunk.source_file}:{chunk.section_title}"
        if source_key in seen_sources:
            continue
        seen_sources.add(source_key)
        support_lines.append(
            f"{chunk.section_title} in {chunk.source_file} shows relevant precedent: {_excerpt(chunk.text, 190)}"
        )

    closing = (
        f"The final response should keep {ORG_PROFILE['organization_name']}'s established "
        "voice, cite measurable results, and make the link between "
        f"{ORG_PROFILE['domain_label']} and practical program delivery explicit."
    )
    return " ".join([opening] + support_lines + [closing]).strip()


def _fallback_longform_section_response(
    grant: GrantOpportunity,
    funding_goal: str,
    section_title: str,
    prompt: str,
    question_type: str,
    evidence_chunks: list[CorpusChunk],
) -> str:
    bullets = _collect_chunk_bullets(evidence_chunks, limit=3)
    first_support = bullets[0] if bullets else (
        f"{ORG_PROFILE['organization_name']} should answer this section using its strongest "
        "documented program examples, outcome data, and mission-aligned language."
    )
    second_support = bullets[1] if len(bullets) > 1 else (
        "The response should connect product access, health education, and community implementation into one coherent story."
    )
    third_support = bullets[2] if len(bullets) > 2 else (
        "The section should close by reinforcing measurable impact, organizational credibility, and fit with the funder's priorities."
    )

    org = ORG_PROFILE["organization_name"]
    paragraph_one = (
        f"In response to '{prompt}', {org} should open with a direct answer that ties "
        f"{section_title.lower()} to its mission to {ORG_PROFILE['mission'].lower()} "
        f"{_question_focus_hint(question_type, funding_goal)} The narrative should frame "
        f"{funding_goal or ORG_PROFILE['domain_label']} as a practical, evidence-driven "
        f"priority and clearly explain why {org} is well positioned for {grant.title}."
    )
    paragraph_two = (
        f"The middle of the response should lean on documented precedent from {org}'s "
        f"existing materials. {first_support} {second_support}"
    )
    paragraph_three = (
        f"The closing paragraph should emphasize why this work is credible, scalable, and measurable. {third_support} "
        f"That combination gives {org} a fuller, funder-ready section draft rather than a generic summary."
    )
    return "\n\n".join([paragraph_one, paragraph_two, paragraph_three])


def _make_longform_section_response(
    grant: GrantOpportunity,
    funding_goal: str,
    section_title: str,
    prompt: str,
    question_type: str,
    evidence_chunks: list[CorpusChunk],
    llm_config: dict | None = None,
) -> str:
    if llm_config and (llm_config.get("api_key") or llm_config.get("provider") == "Ollama (Local)"):
        context_text = "\n\n".join([
            f"Source: {chunk.source_file}\nSection: {chunk.section_title}\nContent: {chunk.text}"
            for chunk in evidence_chunks[:5]
        ])

        system_prompt = (
            f"You are a professional grant writer for {ORG_PROFILE['organization_name']}. "
            f"Your goal is to draft a response for a grant application section based strictly on provided past materials.\n"
            f"Mission: {ORG_PROFILE['mission']}\n\n"
            f"Grant Opportunity: {grant.title}\n"
            f"Funding Goal: {funding_goal}\n"
            f"You must use a professional, persuasive tone appropriate to a {ORG_PROFILE['applicant_type']}.\n"
            f"Whenever possible, ground your claims, data points, and programmatic descriptions on the excerpts provided. Do not use generic placeholders."
        )

        user_prompt = (
            f"Draft a response for the application section titled: '{section_title}'.\n"
            f"Application Prompt/Question: {prompt}\n\n"
            f"Below are excerpts retrieved from previous {ORG_PROFILE['organization_name']} "
            f"applications and reports that are highly relevant to this section:\n\n"
            f"{context_text}\n\n"
            f"Please write a full draft text (roughly 2-4 paragraphs) that directly addresses the prompt using the provided context. Do not include meta-commentary like 'Here is the draft:'."
        )

        try:
            from grant_workspace.llm import call_llm
            response = call_llm(system_prompt, user_prompt, llm_config)
            if response.startswith("Error"):
                return f"{response}\n\nFallback Draft:\n" + _fallback_longform_section_response(grant, funding_goal, section_title, prompt, question_type, evidence_chunks)
            return response
        except Exception as e:
            return f"LLM Generation Error: {e}\n\nFallback Draft:\n" + _fallback_longform_section_response(grant, funding_goal, section_title, prompt, question_type, evidence_chunks)
            
    return _fallback_longform_section_response(
        grant=grant,
        funding_goal=funding_goal,
        section_title=section_title,
        prompt=prompt,
        question_type=question_type,
        evidence_chunks=evidence_chunks,
    )


class UngroundedDraftError(RuntimeError):
    """Raised when drafting is attempted with no documents to draft from.

    Not a defensive nicety. Asked to write a grant application with no evidence,
    the model does not decline; it invents the evidence and states it as fact. A
    measured run with an empty corpus produced invented outcome percentages, a
    named reserve fund, and a citation to an impact report that did not exist,
    all under the organization's name and formatted for a funder.

    Extraction already refuses to guess deadlines and award amounts. Drafting
    gets the same guarantee, enforced here rather than only in the UI so callers
    using this module directly cannot skip it.
    """


def build_proposal_draft(
    grant: GrantOpportunity,
    funding_goal: str,
    corpus_chunks: list[CorpusChunk] | None = None,
    prompt_text: str = "",
    llm_config: dict | None = None,
) -> ProposalDraft:
    available = corpus_chunks if corpus_chunks is not None else load_corpus()
    if not available:
        raise UngroundedDraftError(
            "No source documents are loaded, so there is nothing to ground a draft "
            "in. Add past applications to corpus/applications/ and supporting "
            "material to corpus/supporting/, or upload documents in the sidebar."
        )

    parsed_sections = parse_grant_prompt_sections(grant, prompt_text=prompt_text)
    if not parsed_sections:
        # No user-pasted prompt — let the agent discover the application's full
        # question set from the grant's metadata + detail page.
        parsed_sections = discover_application_prompts(grant, funding_goal, llm_config)
    if not parsed_sections:
        parsed_sections = _fallback_sections(grant, funding_goal)

    section_drafts: list[ProposalSectionDraft] = []
    aggregate_highlights: list[dict] = []
    aggregate_evidence: list[str] = []
    cited_sources: list[str] = []
    combined_sections: list[str] = []

    for section in parsed_sections:
        query = " ".join(
            [
                funding_goal,
                grant.title,
                grant.summary,
                section["title"],
                section["prompt"],
                section.get("question_type", "general"),
                f"{ORG_PROFILE['organization_name']} {ORG_PROFILE['domain_label']} {ORG_PROFILE['applicant_type']}",
            ]
        )
        evidence_chunks = rank_corpus_chunks(query, limit=6, corpus_chunks=corpus_chunks)
        evidence_points: list[str] = []
        source_highlights: list[dict] = []
        section_sources: list[str] = []

        for chunk in evidence_chunks[:4]:
            source_label = f"{chunk.source_file} | {chunk.section_title} | pp. {chunk.page_start}-{chunk.page_end}"
            evidence_points.append(f"{source_label}: {_excerpt(chunk.text, 180)}")
            source_highlights.append(
                {
                    "source_file": chunk.source_file,
                    "collection": chunk.collection_name,
                    "section_title": chunk.section_title,
                    "page_span": f"{chunk.page_start}-{chunk.page_end}",
                    "excerpt": _normalize(_excerpt(chunk.text, 260)),
                }
            )
            citation = f"{chunk.source_file} ({chunk.section_title}, pp. {chunk.page_start}-{chunk.page_end})"
            if citation not in section_sources:
                section_sources.append(citation)
            if citation not in cited_sources:
                cited_sources.append(citation)

        draft_text = _make_section_draft_text(
            grant=grant,
            section_title=section["title"],
            prompt=section["prompt"],
            question_type=section.get("question_type", "general"),
            funding_goal=funding_goal,
            evidence_chunks=evidence_chunks,
        )
        longform_response = _make_longform_section_response(
            grant=grant,
            funding_goal=funding_goal,
            section_title=section["title"],
            prompt=section["prompt"],
            question_type=section.get("question_type", "general"),
            evidence_chunks=evidence_chunks,
            llm_config=llm_config,
        )

        section_drafts.append(
            ProposalSectionDraft(
                title=section["title"],
                prompt=section["prompt"],
                draft_text=draft_text,
                longform_response=longform_response,
                evidence_points=evidence_points,
                cited_sources=section_sources,
                source_highlights=source_highlights,
            )
        )
        combined_sections.append(
            "\n".join(
                [
                    f"## {section['title']}",
                    f"Question: {section['prompt']}",
                    "",
                    longform_response,
                    "",
                    "Sources:",
                    *[f"- {citation}" for citation in section_sources],
                ]
            )
        )

        aggregate_highlights.extend(source_highlights[:5])
        aggregate_evidence.extend(evidence_points[:5])

    org = ORG_PROFILE["organization_name"]

    executive_summary = (
        f"{org} is a strong fit for {grant.title} because its programs directly advance "
        f"{funding_goal or ORG_PROFILE['domain_label']}. The strongest draft should connect "
        f"{', '.join(ORG_PROFILE['funding_priorities'][:3])}, and measurable outcomes to the "
        f"funder's priorities while staying grounded in {org}'s past successful applications "
        "and supporting reports."
    )

    organization_fit = (
        f"The opportunity aligns with {org}'s mission to {ORG_PROFILE['mission'].lower()} "
        f"and with its established strengths in {', '.join(ORG_PROFILE['funding_priorities'][:5])}. "
        "The draft flow maps likely grant prompts into sections, retrieves evidence for each "
        f"section separately, and shows exactly which {org} documents support each part of "
        "the writeup."
    )

    tailored_program_pitch = (
        f"For {grant.title}, {org} should emphasize a practical implementation model, strong "
        "community partnerships, and verifiable impact. Each section below is grounded in "
        "retrieved material from prior grant applications or supporting reports so reviewers "
        "can reuse language with clearer provenance and less manual stitching."
    )

    unique_highlights = []
    seen_excerpts = set()
    for item in aggregate_highlights:
        if item["excerpt"] not in seen_excerpts:
            seen_excerpts.add(item["excerpt"])
            unique_highlights.append(item)

    return ProposalDraft(
        executive_summary=executive_summary,
        organization_fit=organization_fit,
        tailored_program_pitch=tailored_program_pitch,
        evidence_points=aggregate_evidence,
        source_highlights=unique_highlights,
        sections=section_drafts,
        source_citations=cited_sources,
        combined_longform_draft="\n\n".join(combined_sections),
    )
