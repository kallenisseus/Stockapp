from django.core.management.base import BaseCommand

from news.global_intelligence import refresh_global_intelligence


class Command(BaseCommand):
    help = "Fetch and persist global intelligence/news items used by home and AI prediction."

    def add_arguments(self, parser):
        parser.add_argument(
            "--max-items-per-source",
            type=int,
            default=8,
            help="Maximum RSS items to process per configured source.",
        )

    def handle(self, *args, **options):
        max_items_per_source = max(1, int(options["max_items_per_source"]))
        updated = refresh_global_intelligence(max_items_per_source=max_items_per_source)
        self.stdout.write(self.style.SUCCESS(f"Global intelligence rows upserted: {updated}"))
