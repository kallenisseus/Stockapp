from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase

from news.models import CompanyIntelligenceItem
from search.models import Company
from stocks.models import StockAISummary, StoredMetricSnapshot, StoredPriceBar
from stocks.services.ai_context import build_home_ai_context, build_stock_ai_context


class AIContextBuilderTests(TestCase):
    def setUp(self):
        self.company_a = Company.objects.create(
            ticker="ALFA",
            name="Alpha Corp",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )
        self.company_b = Company.objects.create(
            ticker="BETA",
            name="Beta Industries",
            sector="Industrials",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

        self._create_price_history(self.company_a, start_price=100)
        self._create_price_history(self.company_b, start_price=50)
        self._create_metric_snapshot(self.company_a, trailing=18.5, forward=16.0, beta=1.2)
        self._create_metric_snapshot(self.company_b, trailing=12.1, forward=11.5, beta=1.6)

        CompanyIntelligenceItem.objects.create(
            company=self.company_a,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Alpha annual report 2025",
            url="https://example.com/alpha-report",
            source="Company IR",
            item_date=date(2026, 4, 5),
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company_a,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Alpha announces product launch",
            url="https://example.com/alpha-news",
            source="Newswire",
            item_date=date(2026, 4, 7),
        )

    def _create_price_history(self, company, start_price):
        start_date = date(2025, 12, 1)
        for offset in range(120):
            bar_date = start_date + timedelta(days=offset)
            close = start_price + (offset * 0.4)
            StoredPriceBar.objects.create(
                company=company,
                granularity=StoredPriceBar.GRANULARITY_DAILY,
                bar_date=bar_date,
                source_currency="USD",
                open=close - 0.5,
                high=close + 1.0,
                low=close - 1.0,
                close=close,
                volume=10_000 + offset,
            )

    def _create_metric_snapshot(self, company, trailing, forward, beta):
        StoredMetricSnapshot.objects.create(
            company=company,
            snapshot_kind=StoredMetricSnapshot.SNAPSHOT_DAILY,
            snapshot_date=date(2026, 4, 10),
            source_currency="USD",
            trailing_pe=trailing,
            forward_pe=forward,
            price_to_book=2.4,
            market_cap=2_000_000_000,
            enterprise_value=2_400_000_000,
            dividend_yield=0.012,
            beta=beta,
        )

    @patch("stocks.services.ai_context.converted_quote_for_company")
    def test_stock_ai_context_construction_uses_compact_fields(self, converted_quote_for_company_mock):
        converted_quote_for_company_mock.return_value = {
            "current_price": 144.5,
            "source_currency": "USD",
            "previous_close": 143.0,
            "change_price": 1.5,
            "change_percent": 1.05,
        }

        context = build_stock_ai_context(self.company_a, "USD")

        self.assertEqual(context["company"]["ticker"], "ALFA")
        self.assertEqual(context["currency"], "USD")
        self.assertEqual(context["latest_price"], "144.5000")
        self.assertIn("valuation", context)
        self.assertIn("recent_intelligence", context)
        self.assertIn("summary", context)
        self.assertTrue(context["recent_intelligence"]["reports"])

    @patch("stocks.services.ai_context.converted_quote_for_company")
    def test_home_ai_context_uses_summary_cache_for_all_companies(self, converted_quote_for_company_mock):
        converted_quote_for_company_mock.return_value = {
            "current_price": 100.0,
            "source_currency": "USD",
            "previous_close": 99.0,
            "change_price": 1.0,
            "change_percent": 1.01,
        }

        context = build_home_ai_context([self.company_a, self.company_b], "USD")

        self.assertEqual(context["aggregate"]["stock_count"], 2)
        self.assertEqual(len(context["stocks"]), 2)
        self.assertEqual(
            StockAISummary.objects.filter(currency="USD").count(),
            2,
        )

    @patch("stocks.services.ai_context.converted_quote_for_company")
    def test_stock_ai_context_refreshes_when_new_intelligence_arrives(
        self,
        converted_quote_for_company_mock,
    ):
        converted_quote_for_company_mock.return_value = {
            "current_price": 144.5,
            "source_currency": "USD",
            "previous_close": 143.0,
            "change_price": 1.5,
            "change_percent": 1.05,
        }

        first_context = build_stock_ai_context(self.company_a, "USD")
        self.assertEqual(
            first_context["recent_intelligence"]["reports"][0]["title"],
            "Alpha annual report 2025",
        )
        first_refresh = StockAISummary.objects.get(company=self.company_a, currency="USD").refreshed_at
        self.assertIsNotNone(first_refresh)

        CompanyIntelligenceItem.objects.create(
            company=self.company_a,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Alpha annual report 2026",
            url="https://example.com/alpha-report-2026",
            source="Company IR",
            item_date=date(2026, 4, 17),
        )

        second_context = build_stock_ai_context(self.company_a, "USD")
        self.assertEqual(
            second_context["recent_intelligence"]["reports"][0]["title"],
            "Alpha annual report 2026",
        )
        refreshed = StockAISummary.objects.get(company=self.company_a, currency="USD").refreshed_at
        self.assertIsNotNone(refreshed)
        self.assertGreaterEqual(refreshed, first_refresh)
