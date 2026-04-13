from django.core.management.base import BaseCommand

from search.models import Company
from stocks.history_store import sync_company_metric_snapshot, sync_company_price_history


class Command(BaseCommand):
    help = (
        "Populate persistent stock history. Price history can be backfilled for 5 years; "
        "metric snapshots store the current source values from the run date."
    )

    def add_arguments(self, parser):
        parser.add_argument("--ticker", help="Sync a single ticker")
        parser.add_argument("--limit", type=int, help="Limit number of companies")
        parser.add_argument(
            "--skip-metrics",
            action="store_true",
            help="Skip current metric snapshots and backfill price history only",
        )

    def handle(self, *args, **options):
        queryset = Company.objects.order_by("ticker")
        ticker = options.get("ticker")
        limit = options.get("limit")
        skip_metrics = options.get("skip_metrics", False)

        if ticker:
            queryset = queryset.filter(ticker__iexact=ticker.strip())
        if limit:
            queryset = queryset[:limit]

        companies = list(queryset)
        total = len(companies)
        if not total:
            self.stdout.write(self.style.WARNING("No companies matched the requested selection."))
            return

        self.stdout.write(
            self.style.NOTICE(
                f"Syncing {total} compan{'y' if total == 1 else 'ies'} "
                f"({'prices only' if skip_metrics else 'prices + current metrics'})."
            )
        )

        price_ok = 0
        metric_ok = 0
        for index, company in enumerate(companies, start=1):
            price_result = sync_company_price_history(company)
            if price_result["daily_count"] or price_result["weekly_count"]:
                price_ok += 1

            if not skip_metrics:
                metric_snapshot = sync_company_metric_snapshot(company)
                if metric_snapshot is not None:
                    metric_ok += 1

            if index % 25 == 0 or index == total:
                self.stdout.write(
                    f"[{index}/{total}] {company.ticker}: "
                    f"price={price_result['daily_count']} daily/{price_result['weekly_count']} weekly"
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Completed sync. Price history updated for {price_ok}/{total} companies; "
                f"metric snapshots updated for {metric_ok}/{total}."
            )
        )
