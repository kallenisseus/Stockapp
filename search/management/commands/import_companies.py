import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from search.models import Company


class Command(BaseCommand):
    help = "Import company data from CSV files"

    def handle(self, *args, **options):
        base_dir = Path(settings.BASE_DIR)
        data_candidates = [base_dir / "data", base_dir.parent / "data"]

        def csv_path(filename):
            for data_dir in data_candidates:
                candidate = data_dir / filename
                if candidate.exists():
                    return candidate
            # Keep a predictable path in error output if missing.
            return base_dir / "data" / filename

        csv_configs = [
            {
                "path": csv_path("svenska.csv"),
                "market": "Nasdaq Stockholm",
                "country": "Sweden",
                "mapping": {
                    "ticker": "Info - Ticker",
                    "name": "Company",
                    "sector": "Info - Sector",
                },
            },
            {
                "path": csv_path("global.csv"),
                "market": "Global",
                "country_field": "Country",
                "mapping": {
                    "ticker": "Symbol",
                    "name": "Name",
                    "sector": "Sector",
                },
            },
        ]

        for config in csv_configs:
            try:
                self.stdout.write(f"Reading from: {config['path'].resolve()}")
                with open(config["path"], "r", encoding="utf-8-sig") as file_obj:
                    reader = csv.DictReader(file_obj)
                    for row in reader:
                        self.process_row(row, config)
                self.stdout.write(self.style.SUCCESS(f"Imported {config['path'].name}"))
            except FileNotFoundError:
                self.stdout.write(
                    self.style.ERROR(f"ERROR: File not found: {config['path'].resolve()}")
                )
            except Exception as exc:
                self.stdout.write(self.style.ERROR(f"ERROR during import: {exc}"))

        self.stdout.write(self.style.SUCCESS("Import completed"))

    def process_row(self, row, config):
        ticker = row[config["mapping"]["ticker"]].strip()
        name = row[config["mapping"]["name"]].strip()
        sector = row[config["mapping"]["sector"]].strip()
        country = config.get("country", row.get(config.get("country_field", ""), "")).strip()

        Company.objects.update_or_create(
            ticker=ticker,
            defaults={
                "name": name,
                "sector": sector,
                "market": config["market"],
                "country": country,
            },
        )
