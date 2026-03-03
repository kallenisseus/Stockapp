# news/views.py
from django.shortcuts import render
from news.utils import get_companies_from_db, get_company_website_from_bolagsverket, scrape_financial_reports

def swedish_reports():
    """
    Fetch Swedish company reports and return as a dictionary.
    Can be reused by other views.
    """
    companies = get_companies_from_db(limit=50)
    all_reports = {}

    for c in companies:
        website = get_company_website_from_bolagsverket(c.name)
        if website:
            reports = scrape_financial_reports(website)
            all_reports[c.ticker] = reports
        else:
            all_reports[c.ticker] = []

    return all_reports


def news_page(request):
    """
    Renders the main news page, including Swedish reports.
    """
    reports = swedish_reports()  # reuse logic
    context = {"all_reports": reports}

    return render(request, "news/news.html", context)



