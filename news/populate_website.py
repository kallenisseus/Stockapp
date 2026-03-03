# stockapp/news/populate_websites_google.py
import os
import django
from googlesearch import search
from search.models import Company

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stockapp.settings")
django.setup()

def get_website_from_google(company_name, max_results=5):
    """
    Try to find the company's official website using Google search.
    """
    query = f"{company_name} site:.se OR site:.com"
    for url in search(query, num=max_results, stop=max_results, pause=2):
        # Basic filter: ignore social media, Wikipedia, etc.
        if any(x in url for x in ["linkedin.com", "facebook.com", "wikipedia.org", "twitter.com"]):
            continue
        return url
    return None

def populate_websites_from_google():
    companies = Company.objects.filter(country="Sweden")
    
    for c in companies:
        if not getattr(c, "website", None):
            website = get_website_from_google(c.name)
            if website:
                c.website = website
                c.save()
                print(f"Saved website for {c.ticker}: {website}")
            else:
                print(f"No website found for {c.ticker}")

if __name__ == "__main__":
    populate_websites_from_google()
