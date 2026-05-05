# StockP\stockapp\search\models.py
from django.db import models

class Company(models.Model):
    ticker = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    sector = models.CharField(max_length=100)
    market = models.CharField(max_length=50)  
    country = models.CharField(max_length=50)
    website = models.URLField(blank=True, null=True)
    last_intelligence_check_at = models.DateTimeField(null=True, blank=True)
    
    def __str__(self):
        return f"{self.ticker} - {self.name}"

    class Meta:
        verbose_name_plural = "Companies"
