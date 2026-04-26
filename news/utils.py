# stockapp/news/utils.py

from search.models import Company
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

# -----------------------------
# 1ï¸âƒ£ DB helper
# -----------------------------
def get_companies_from_db(limit=50):
    """
    Fetch tickers and company names from the database.
    """
    return Company.objects.all()[:limit]  # limit for testing


# -----------------------------
# 2ï¸âƒ£ Bolagsverket API helpers
# -----------------------------
def normalize_name_for_api(name: str) -> str:
    """
    Adjust company name for Bolagsverket API search.
    """
    return name.strip().replace("â€™", "'").replace("&", "and")


def get_company_website_from_bolagsverket(name: str):
    """
    Query Bolagsverket API for company info.
    Returns the official website if available.
    """
    normalized_name = normalize_name_for_api(name)
    api_url = f"https://api.bolagsverket.se/v1/companies?name={normalized_name}"  # example
    headers = {"Accept": "application/json"}
    
    try:
        resp = requests.get(api_url, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        
        if "companies" in data and len(data["companies"]) > 0:
            return data["companies"][0].get("website")
    except Exception as e:
        print(f"Bolagsverket API error for {name}: {e}")
    
    return None


# -----------------------------
# 3ï¸âƒ£ Scraper for PDFs
# -----------------------------
def scrape_financial_reports(website_url, keywords=None):
    """
    Scrape company website for quarterly/annual report PDFs.
    """
    if keywords is None:
        keywords = ["quarter", "q1", "q2", "q3", "q4", "annual", "Ã¥rsredovisning"]

    try:
        resp = requests.get(website_url, timeout=10)
        resp.raise_for_status()
    except Exception as e:
        print(f"Error accessing {website_url}: {e}")
        return []

    soup = BeautifulSoup(resp.content, "html.parser")
    report_links = []

    for a in soup.find_all("a", href=True):
        text = a.text.lower()
        if any(k.lower() in text for k in keywords) and a["href"].endswith(".pdf"):
            link = a["href"]
            if not link.startswith("http"):
                link = urljoin(website_url, link)
            report_links.append(link)
    
    return report_links


# -----------------------------
# 4ï¸âƒ£ Full pipeline
# -----------------------------
def fetch_reports_for_companies(limit=50):
    """
    Fetch company websites from Bolagsverket and scrape financial PDFs.
    Saves website URLs in the DB for future use.
    """
    companies = get_companies_from_db(limit=limit)
    
    for c in companies:
        website = getattr(c, 'website', None)
        
        if not website:
            website = get_company_website_from_bolagsverket(c.name)
            if website:
                c.website = website  # save the original website
                c.save()
        
        if website:
            reports = scrape_financial_reports(website)
            print(f"{c.ticker} ({c.name}) reports:", reports)
        else:
            print(f"No website found for {c.ticker} ({c.name})")
