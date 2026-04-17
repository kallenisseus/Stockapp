from django.core.management.base import BaseCommand

from search.models import Company
from stocks.services.ai_context import refresh_stock_ai_summary


class Command(BaseCommand):
    help = "Refresh compact AI summaries for stocks (used by homepage and stock assistants)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--currency",
            default="USD",
            help="Target summary currency (default: USD).",
        )
        parser.add_argument(
            "--ticker",
            action="append",
            dest="tickers",
            help="Optional ticker filter. Can be used multiple times.",
        )

    def handle(self, *args, **options):
        currency = options["currency"]
        tickers = options.get("tickers") or []

        queryset = Company.objects.all().order_by("ticker")
        if tickers:
            normalized = [ticker.strip().upper() for ticker in tickers if ticker.strip()]
            queryset = queryset.filter(ticker__in=normalized)

        count = 0
        for company in queryset:
            refresh_stock_ai_summary(company, currency)
            count += 1

        self.stdout.write(self.style.SUCCESS(f"Refreshed {count} stock AI summaries ({currency})."))
