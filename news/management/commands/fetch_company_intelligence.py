import json

from django.core.management.base import BaseCommand, CommandError

from news.company_intelligence import fetch_company_intelligence
from search.models import Company


class Command(BaseCommand):
    help = "Fetches reports, official updates, SEC items, and core metrics for a company."

    def add_arguments(self, parser):
        parser.add_argument("ticker", type=str, help="Ticker symbol, for example AAK or AAPL")

    def handle(self, *args, **options):
        ticker = options["ticker"].strip()
        company = Company.objects.filter(ticker__iexact=ticker).first()
        if not company:
            raise CommandError(f"Ticker not found: {ticker}")

        payload = fetch_company_intelligence(company)
        self.stdout.write(json.dumps(payload, indent=2))
