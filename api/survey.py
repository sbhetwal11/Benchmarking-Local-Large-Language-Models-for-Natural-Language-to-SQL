"""
Industry sentiment survey for the Biopharma LLM Research paper.

Collects anonymous responses from biopharma professionals on:
  - Local vs cloud AI deployment preferences
  - Adoption barriers (skills, data silos, culture, regulation)
  - Investment priorities and regulatory concerns
  - Satisfaction with current AI tooling

Responses stored in research/survey_responses.json (append-only).
Aggregated analytics served via get_survey_results().
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_RESPONSES_PATH = Path(__file__).parent.parent / "research" / "survey_responses.json"

# ── Survey definition ────────────────────────────────────────────────

SURVEY_DEFINITION = {
    "version": "1.0",
    "title": "Industry Sentiment: Local vs Cloud AI in Biopharmaceutical Manufacturing",
    "description": (
        "Anonymous survey for academic research on LLM deployment preferences in biopharma. "
        "Results will be published in an academic paper. No personally identifiable information is collected."
    ),
    "sections": [
        {
            "id": "demographics",
            "title": "Organisation Profile",
            "questions": [
                {
                    "id": "org_type",
                    "text": "What best describes your organisation?",
                    "type": "single_choice",
                    "required": True,
                    "options": [
                        "Large pharma (>10,000 employees)",
                        "Mid-size pharma (1,000–10,000 employees)",
                        "Small/Emerging biotech (<1,000 employees)",
                        "CRO / CMO",
                        "Academic / Research institution",
                        "Regulatory body / Government",
                        "Other",
                    ],
                },
                {
                    "id": "role_level",
                    "text": "What is your role level?",
                    "type": "single_choice",
                    "required": True,
                    "options": ["C-Suite / VP", "Director / Senior Manager", "Manager / Scientist", "Analyst / Associate", "Student / Intern"],
                },
                {
                    "id": "department",
                    "text": "Which department are you primarily associated with?",
                    "type": "single_choice",
                    "required": True,
                    "options": ["Manufacturing / Operations", "Quality / Regulatory", "R&D / Drug Discovery", "Clinical Development", "IT / Data Science", "Finance / Strategy", "Other"],
                },
            ],
        },
        {
            "id": "ai_usage",
            "title": "Current AI Deployment",
            "questions": [
                {
                    "id": "ai_in_use",
                    "text": "Does your organisation currently use AI/LLMs for data analysis?",
                    "type": "single_choice",
                    "required": True,
                    "options": ["Yes, actively in production", "Yes, in pilot/evaluation", "Planning to within 12 months", "No plans currently"],
                },
                {
                    "id": "deployment_preference",
                    "text": "What is your preferred AI deployment model?",
                    "type": "single_choice",
                    "required": True,
                    "options": ["Fully on-premises / local", "Hybrid (on-prem + managed cloud)", "Managed private cloud (e.g. Azure OpenAI, AWS Bedrock)", "Public cloud API (e.g. OpenAI, Google)", "No preference / unsure"],
                },
                {
                    "id": "data_sensitivity",
                    "text": "How sensitive is the manufacturing data you work with?",
                    "type": "single_choice",
                    "required": True,
                    "options": ["Highly sensitive (IP, formulations, clinical)", "Moderately sensitive (operational metrics)", "Low sensitivity (aggregated / anonymised)", "Unsure"],
                },
            ],
        },
        {
            "id": "barriers",
            "title": "Adoption Barriers",
            "questions": [
                {
                    "id": "top_barriers",
                    "text": "What are the top barriers to AI adoption in your organisation? (Select all that apply)",
                    "type": "multi_choice",
                    "required": True,
                    "options": [
                        "Lack of skilled personnel",
                        "Data silos / fragmented datasets",
                        "Cultural resistance / change management",
                        "Regulatory uncertainty",
                        "Budget constraints",
                        "Data privacy / security concerns",
                        "Lack of management buy-in",
                        "Integration with legacy systems",
                        "No significant barriers",
                    ],
                },
                {
                    "id": "regulatory_concern",
                    "text": "How concerned is your organisation about AI regulatory compliance (EU AI Act, FDA, GxP)?",
                    "type": "scale",
                    "required": True,
                    "min": 1,
                    "max": 5,
                    "labels": {"1": "Not concerned", "5": "Extremely concerned"},
                },
                {
                    "id": "skills_gap",
                    "text": "How significant is the AI skills gap in your organisation?",
                    "type": "scale",
                    "required": True,
                    "min": 1,
                    "max": 5,
                    "labels": {"1": "No gap", "5": "Critical gap"},
                },
            ],
        },
        {
            "id": "local_vs_cloud",
            "title": "Local vs Cloud AI Sentiment",
            "questions": [
                {
                    "id": "local_benefit_priority",
                    "text": "What is the most important benefit of local/on-premises AI for your use case?",
                    "type": "single_choice",
                    "required": True,
                    "options": [
                        "Data sovereignty / IP protection",
                        "Regulatory compliance (GxP, HIPAA, GDPR)",
                        "Lower long-term cost",
                        "Reduced latency",
                        "No dependency on internet / third parties",
                        "Local AI is not a priority for us",
                    ],
                },
                {
                    "id": "cloud_concern",
                    "text": "What is your primary concern with public cloud AI APIs?",
                    "type": "single_choice",
                    "required": True,
                    "options": [
                        "Data leaves the organisation",
                        "Vendor lock-in",
                        "Cost unpredictability",
                        "Hallucination / accuracy risk",
                        "Compliance risk",
                        "No significant concern",
                    ],
                },
                {
                    "id": "local_ai_satisfaction",
                    "text": "If you use local AI models, how satisfied are you with their performance vs cloud alternatives?",
                    "type": "scale",
                    "required": False,
                    "min": 1,
                    "max": 5,
                    "labels": {"1": "Much worse than cloud", "3": "Comparable", "5": "Better than cloud"},
                },
                {
                    "id": "sovereign_ai_importance",
                    "text": "How important is 'sovereign AI' (full on-premises control) to your organisation's strategy?",
                    "type": "scale",
                    "required": True,
                    "min": 1,
                    "max": 5,
                    "labels": {"1": "Not important", "5": "Strategic priority"},
                },
            ],
        },
        {
            "id": "investment",
            "title": "Investment & Future Plans",
            "questions": [
                {
                    "id": "ai_investment_priority",
                    "text": "What is AI's priority level in your organisation's technology investment for 2025–2026?",
                    "type": "single_choice",
                    "required": True,
                    "options": ["#1 priority", "Top 3 priority", "Important but not top priority", "Low priority", "No investment planned"],
                },
                {
                    "id": "expected_roi_timeline",
                    "text": "What ROI timeline do you expect for local AI deployment?",
                    "type": "single_choice",
                    "required": False,
                    "options": ["< 3 months", "3–6 months", "6–12 months", "1–2 years", "> 2 years", "Unsure / not evaluated"],
                },
                {
                    "id": "open_feedback",
                    "text": "Any additional comments on local AI deployment in biopharma manufacturing? (optional)",
                    "type": "text",
                    "required": False,
                    "max_length": 500,
                },
            ],
        },
    ],
}


def submit_response(answers: dict) -> dict:
    """
    Save a survey response. Returns the saved entry with its ID.

    Args:
        answers: dict mapping question_id → answer value
    """
    entry = {
        "response_id": str(uuid.uuid4()),
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "answers": answers,
    }

    existing = _load_responses()
    existing.append(entry)
    _save_responses(existing)

    return {"response_id": entry["response_id"], "submitted_at": entry["submitted_at"]}


def get_survey_results() -> dict:
    """Return aggregated survey analytics."""
    responses = _load_responses()
    if not responses:
        return {"total_responses": 0, "aggregations": {}, "definition": SURVEY_DEFINITION}

    all_answers: list[dict] = [r["answers"] for r in responses]
    n = len(all_answers)

    aggregations: dict[str, Any] = {}

    # Process each question
    for section in SURVEY_DEFINITION["sections"]:
        for q in section["questions"]:
            qid = q["id"]
            qtype = q["type"]

            values = [a.get(qid) for a in all_answers if a.get(qid) is not None]
            if not values:
                continue

            if qtype == "single_choice":
                counts: dict[str, int] = {}
                for v in values:
                    counts[v] = counts.get(v, 0) + 1
                aggregations[qid] = {
                    "type": "single_choice",
                    "question": q["text"],
                    "response_count": len(values),
                    "counts": counts,
                    "percentages": {k: round(v * 100.0 / len(values), 1) for k, v in counts.items()},
                }

            elif qtype == "multi_choice":
                counts = {}
                for v in values:
                    if isinstance(v, list):
                        for item in v:
                            counts[item] = counts.get(item, 0) + 1
                    elif isinstance(v, str):
                        counts[v] = counts.get(v, 0) + 1
                aggregations[qid] = {
                    "type": "multi_choice",
                    "question": q["text"],
                    "response_count": len(values),
                    "counts": counts,
                    "percentages": {k: round(v * 100.0 / len(values), 1) for k, v in counts.items()},
                }

            elif qtype == "scale":
                numeric = [int(v) for v in values if str(v).isdigit()]
                if numeric:
                    aggregations[qid] = {
                        "type": "scale",
                        "question": q["text"],
                        "response_count": len(numeric),
                        "mean": round(sum(numeric) / len(numeric), 2),
                        "min": min(numeric),
                        "max": max(numeric),
                        "distribution": {str(i): numeric.count(i) for i in range(1, 6)},
                    }

    # Cross-tabulations useful for the paper
    cross_tabs = _cross_tabulate(all_answers)

    return {
        "total_responses": n,
        "collected_since": responses[0]["submitted_at"] if responses else None,
        "latest_response": responses[-1]["submitted_at"] if responses else None,
        "aggregations": aggregations,
        "cross_tabs": cross_tabs,
        "definition": SURVEY_DEFINITION,
    }


def _cross_tabulate(answers: list[dict]) -> dict:
    """Generate cross-tabulations for the paper's Discussion section."""
    out: dict[str, Any] = {}

    # deployment_preference × top_barriers
    pref_barriers: dict[str, dict] = {}
    for a in answers:
        pref = a.get("deployment_preference")
        barriers = a.get("top_barriers", [])
        if pref and barriers:
            if pref not in pref_barriers:
                pref_barriers[pref] = {}
            for b in (barriers if isinstance(barriers, list) else [barriers]):
                pref_barriers[pref][b] = pref_barriers[pref].get(b, 0) + 1
    if pref_barriers:
        out["deployment_vs_barriers"] = pref_barriers

    # org_type × sovereign_ai_importance (mean score)
    org_sovereign: dict[str, list] = {}
    for a in answers:
        org = a.get("org_type")
        score = a.get("sovereign_ai_importance")
        if org and score and str(score).isdigit():
            org_sovereign.setdefault(org, []).append(int(score))
    if org_sovereign:
        out["org_type_vs_sovereign_ai_mean"] = {
            k: round(sum(v) / len(v), 2) for k, v in org_sovereign.items()
        }

    # regulatory_concern mean by deployment_preference
    pref_reg: dict[str, list] = {}
    for a in answers:
        pref = a.get("deployment_preference")
        score = a.get("regulatory_concern")
        if pref and score and str(score).isdigit():
            pref_reg.setdefault(pref, []).append(int(score))
    if pref_reg:
        out["deployment_vs_regulatory_concern_mean"] = {
            k: round(sum(v) / len(v), 2) for k, v in pref_reg.items()
        }

    return out


def get_raw_responses() -> list[dict]:
    """Return all raw responses (for export)."""
    return _load_responses()


def _load_responses() -> list[dict]:
    if not _RESPONSES_PATH.exists():
        return []
    try:
        data = json.loads(_RESPONSES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_responses(responses: list[dict]) -> None:
    _RESPONSES_PATH.parent.mkdir(parents=True, exist_ok=True)
    _RESPONSES_PATH.write_text(json.dumps(responses, indent=2, default=str), encoding="utf-8")
