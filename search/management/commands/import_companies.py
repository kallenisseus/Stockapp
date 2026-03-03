import csv
import os
from django.conf import settings
from django.core.management.base import BaseCommand
from search.models import Company

class Command(BaseCommand):
    help = 'Importerar bolagsdata från CSV-filer'
    
    def handle(self, *args, **options):
        # Sökvägar relativt till BASE_DIR (stockapp/stockapp/)
        csv_configs = [
            {
                'path': os.path.join(settings.BASE_DIR, '..', 'data', 'svenska.csv'),
                'market': 'Nasdaq Stockholm',
                'country': 'Sweden',
                'mapping': {
                    'ticker': 'Info - Ticker',
                    'name': 'Company',
                    'sector': 'Info - Sector'
                }
            },
            {
                'path': os.path.join(settings.BASE_DIR, '..', 'data', 'global.csv'),
                'market': 'Global',
                'country_field': 'Country',
                'mapping': {
                    'ticker': 'Symbol',
                    'name': 'Name',
                    'sector': 'Sector'
                }
            }
        ]
        
        for config in csv_configs:
            try:
                self.stdout.write(f"Försöker läsa från: {os.path.abspath(config['path'])}")
                with open(config['path'], 'r', encoding='utf-8-sig') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        self.process_row(row, config)
                self.stdout.write(self.style.SUCCESS(f"Importerade från {os.path.basename(config['path'])}"))
            except FileNotFoundError:
                self.stdout.write(self.style.ERROR(f"FEL: Fil hittades inte: {os.path.abspath(config['path'])}"))
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"FEL vid import: {str(e)}"))
        
        self.stdout.write(self.style.SUCCESS('Import slutförd'))

    def process_row(self, row, config):
        ticker = row[config['mapping']['ticker']].strip()
        name = row[config['mapping']['name']].strip()
        sector = row[config['mapping']['sector']].strip()
        country = config.get('country', row.get(config.get('country_field', ''))).strip()
        
        Company.objects.update_or_create(
            ticker=ticker,
            defaults={
                'name': name,
                'sector': sector,
                'market': config['market'],
                'country': country
            }
        )