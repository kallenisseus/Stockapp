"""Prediction input: report and filing summaries."""

from .company_news import latest_intelligence_row


def _as_text(value, *, max_chars=None):
    text = str(value or "").strip()
    if max_chars and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def shape_latest_report(stock):
    """Return the latest report summary stored on a company intelligence row."""
    row = latest_intelligence_row(stock, "reports")
    if not row:
        return {"date": None, "summary": "", "key_numbers": "", "price_on_date": None}
    report = row.get("report_summary") if isinstance(row.get("report_summary"), dict) else {}
    key_numbers = [
        report.get("reported_period"),
        report.get("revenue_growth"),
        report.get("ebit_margin"),
        report.get("guidance_change"),
    ]
    return {
        "date": row.get("date"),
        "summary": _as_text(report.get("summary") or row.get("title"), max_chars=420),
        "key_numbers": _as_text(" | ".join(part for part in key_numbers if part), max_chars=360),
        "price_on_date": row.get("price_on_date"),
    }

