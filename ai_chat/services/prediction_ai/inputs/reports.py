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
        report.get("period"),
        report.get("revenue"),
        report.get("revenue_growth"),
        report.get("ebit"),
        report.get("ebit_margin"),
        report.get("cash"),
        report.get("debt"),
        report.get("guidance"),
    ]
    return {
        "date": row.get("date"),
        "summary": _as_text(row.get("summary") or report.get("summary") or row.get("title"), max_chars=420),
        "key_numbers": _as_text(" | ".join(part for part in key_numbers if part), max_chars=360),
        "price_on_date": row.get("price_on_date"),
        "red_flags": report.get("red_flags") if isinstance(report.get("red_flags"), list) else [],
        "special_situations": report.get("special_situations") if isinstance(report.get("special_situations"), list) else [],
    }


def shape_fundamental_snapshot(stock):
    """Return latest structured fundamentals extracted from the latest report row."""
    row = latest_intelligence_row(stock, "reports")
    if not row:
        return {}
    report = row.get("report_summary") if isinstance(row.get("report_summary"), dict) else {}
    return {
        "latest_report_date": row.get("date"),
        "period": report.get("period", ""),
        "summary": _as_text(report.get("summary") or row.get("summary"), max_chars=420),
        "revenue": report.get("revenue", ""),
        "revenue_growth": report.get("revenue_growth", ""),
        "gross_margin": report.get("gross_margin", ""),
        "ebit": report.get("ebit", ""),
        "ebit_margin": report.get("ebit_margin", ""),
        "net_income": report.get("net_income", ""),
        "eps": report.get("eps", ""),
        "cash": report.get("cash", ""),
        "debt": report.get("debt", ""),
        "free_cash_flow": report.get("free_cash_flow", ""),
        "guidance": report.get("guidance", ""),
        "capex": report.get("capex", ""),
        "order_backlog": report.get("order_backlog", ""),
        "customer_concentration": report.get("customer_concentration", ""),
        "management_tone": report.get("management_tone", ""),
        "red_flags": report.get("red_flags") if isinstance(report.get("red_flags"), list) else [],
        "why_it_matters_5_20d": (
            report.get("why_it_matters_5_20d")
            if isinstance(report.get("why_it_matters_5_20d"), list)
            else []
        ),
        "why_it_matters_long_term": (
            report.get("why_it_matters_long_term")
            if isinstance(report.get("why_it_matters_long_term"), list)
            else []
        ),
        "special_situations": (
            report.get("special_situations")
            if isinstance(report.get("special_situations"), list)
            else []
        ),
    }

