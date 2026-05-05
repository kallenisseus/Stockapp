"""Prompts for company-analysis memory generation."""

import json

def _build_initial_analysis_prompt(context):
    return (
        "Build a high-signal baseline memo and initial rolling thesis for this stock.\n"
        "Use only provided context, keep concise, and avoid speculation without evidence.\n"
        "For each event row, provide direction as positive/negative/mixed/neutral whenever possible.\n"
        "Use uncertain only when evidence is genuinely ambiguous.\n"
        "For each event row, include horizon_relevance_5_20d as high/medium/low/uncertain.\n"
        "In baseline_memo, include compact keyword arrays for business_keywords, geography_keywords, and risk_keywords.\n"
        "In baseline_memo.investment_profile, classify the stock type, size bucket, style, sector themes, cyclicality, and risk profile.\n"
        "Output valid JSON matching schema exactly.\n\n"
        f"Context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )

def _build_incremental_analysis_prompt(summary_payload, context):
    return (
        "Update only rolling thesis using post-cutoff evidence.\n"
        "Do not restate old baseline details unless required for causal continuity.\n"
        "For each event row, provide direction as positive/negative/mixed/neutral whenever possible.\n"
        "Use uncertain only when evidence is genuinely ambiguous.\n"
        "For each event row, include horizon_relevance_5_20d as high/medium/low/uncertain.\n"
        "Output valid JSON matching schema exactly.\n\n"
        f"Existing summary JSON:\n{json.dumps(summary_payload, ensure_ascii=False)}\n\n"
        f"Post-cutoff context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )

def _system_prompt():
    return (
        "You are a stock-analysis memory engine for a paper-portfolio product.\n"
        "Rules:\n"
        "1) Use only provided context.\n"
        "2) Be explicit with exact dates.\n"
        "3) Keep output compact, evidence-grounded, and machine-readable.\n"
        "4) Label event direction clearly (positive/negative/mixed/neutral) whenever possible.\n"
        "5) Add 5-20 day horizon relevance tags (high/medium/low/uncertain) for events.\n"
        "6) Do not produce investment advice.\n"
        "7) Return JSON only."
    )

