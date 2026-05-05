from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
import pandas as pd

from news.models import CompanyIntelligenceItem
from search.models import Company

from .history import (
    aggregate_weekly_price_rows,
    build_metric_history_payload,
    get_price_sync_marker,
    get_company_price_history,
    persist_metric_snapshot,
    replace_company_price_history,
    sync_company_price_history,
)
from .models import StoredMetricSnapshot, StoredPriceBar, StoredPriceSyncMarker
from .services.ai_context import build_stock_summary_payload
from .views import build_tick_positions


class ChartTickPositionTests(TestCase):
    def test_intraday_ticks_align_to_first_point_in_each_hour(self):
        dataset = [
            {"date": "2026-01-02T08:00:00+00:00"},
            {"date": "2026-01-02T08:15:00+00:00"},
            {"date": "2026-01-02T09:00:00+00:00"},
            {"date": "2026-01-02T09:30:00+00:00"},
        ]

        self.assertEqual(
            build_tick_positions(dataset, "1d"),
            [
                {"index": 0, "label": "09:00"},
                {"index": 2, "label": "10:00"},
            ],
        )

    def test_intraday_ticks_use_first_candle_after_missing_hour_boundary(self):
        dataset = [
            {"date": "2026-01-02T08:00:00+00:00"},
            {"date": "2026-01-02T08:15:00+00:00"},
            {"date": "2026-01-02T09:01:00+00:00"},
            {"date": "2026-01-02T10:02:00+00:00"},
            {"date": "2026-01-02T11:01:00+00:00"},
            {"date": "2026-01-02T12:01:00+00:00"},
        ]

        self.assertEqual(
            build_tick_positions(dataset, "1d"),
            [
                {"index": 0, "label": "09:00"},
                {"index": 2, "label": "10:00"},
                {"index": 3, "label": "11:00"},
                {"index": 4, "label": "12:00"},
                {"index": 5, "label": "13:00"},
            ],
        )

    def test_intraday_ticks_skip_half_hour_open_and_start_at_next_full_hour(self):
        dataset = [
            {"date": "2026-06-01T12:30:00+00:00"},
            {"date": "2026-06-01T13:00:00+00:00"},
            {"date": "2026-06-01T14:00:00+00:00"},
        ]

        self.assertEqual(
            build_tick_positions(dataset, "1d"),
            [
                {"index": 1, "label": "15:00"},
                {"index": 2, "label": "16:00"},
            ],
        )

    def test_intraday_ticks_use_seven_hour_labels_when_more_than_seven_hours_are_available(self):
        dataset = [
            {"date": f"2026-01-02T{hour:02d}:00:00+00:00"}
            for hour in range(8, 17)
        ]

        self.assertEqual(
            build_tick_positions(dataset, "1d"),
            [
                {"index": 0, "label": "09:00"},
                {"index": 1, "label": "10:00"},
                {"index": 3, "label": "12:00"},
                {"index": 4, "label": "13:00"},
                {"index": 5, "label": "14:00"},
                {"index": 7, "label": "16:00"},
                {"index": 8, "label": "17:00"},
            ],
        )

    def test_one_year_ticks_skip_partial_first_month(self):
        dataset = [
            {"date": "2025-03-29"},
            {"date": "2025-03-31"},
            {"date": "2025-04-01"},
            {"date": "2025-05-02"},
        ]

        self.assertEqual(
            build_tick_positions(dataset, "1y"),
            [
                {"index": 2, "label": "Apr"},
                {"index": 3, "label": "May"},
            ],
        )

    def test_one_month_ticks_are_limited_to_seven_evenly_spaced_labels(self):
        dataset = [
            {"date": f"2026-03-{day:02d}T14:00:00+00:00"}
            for day in range(1, 16)
        ]

        ticks = build_tick_positions(dataset, "1mo")

        self.assertEqual(len(ticks), 5)
        self.assertEqual(ticks[0]["index"], 0)
        self.assertEqual(ticks[-1]["index"], 12)
        self.assertEqual(ticks[0]["label"], "01 Mar")
        self.assertEqual(ticks[-1]["label"], "13 Mar")
        self.assertEqual([tick["index"] for tick in ticks], [0, 3, 6, 9, 12])
        self.assertTrue(all(left["index"] < right["index"] for left, right in zip(ticks, ticks[1:])))

    def test_one_month_ticks_use_even_trading_day_steps_without_weekend_clustering(self):
        dataset = [
            {"date": "2026-03-02T14:00:00+00:00"},
            {"date": "2026-03-03T14:00:00+00:00"},
            {"date": "2026-03-04T14:00:00+00:00"},
            {"date": "2026-03-05T14:00:00+00:00"},
            {"date": "2026-03-06T14:00:00+00:00"},
            {"date": "2026-03-09T14:00:00+00:00"},
            {"date": "2026-03-10T14:00:00+00:00"},
            {"date": "2026-03-11T14:00:00+00:00"},
            {"date": "2026-03-12T14:00:00+00:00"},
            {"date": "2026-03-13T14:00:00+00:00"},
        ]

        ticks = build_tick_positions(dataset, "1mo")

        self.assertEqual([tick["index"] for tick in ticks], [0, 2, 4, 6, 8])
        self.assertEqual([tick["label"] for tick in ticks], ["02 Mar", "04 Mar", "06 Mar", "10 Mar", "12 Mar"])

    def test_one_year_ticks_are_evenly_spaced_across_available_months(self):
        dataset = [
            {"date": f"2025-{month:02d}-01"}
            for month in range(1, 13)
        ]

        ticks = build_tick_positions(dataset, "1y")

        self.assertEqual(len(ticks), 6)
        self.assertEqual(ticks[0]["index"], 0)
        self.assertEqual(ticks[-1]["index"], 10)
        self.assertEqual(ticks[0]["label"], "Jan")
        self.assertEqual(ticks[-1]["label"], "Nov")
        self.assertEqual([tick["label"] for tick in ticks], ["Jan", "Mar", "May", "Jul", "Sep", "Nov"])
        self.assertTrue(all(left["index"] < right["index"] for left, right in zip(ticks, ticks[1:])))

    def test_one_month_ticks_use_first_available_trading_day_label(self):
        dataset = [
            {"date": "2026-04-30T14:00:00+00:00"},
            {"date": "2026-05-02T14:00:00+00:00"},
            {"date": "2026-05-03T14:00:00+00:00"},
        ]

        self.assertEqual(
            build_tick_positions(dataset, "1mo"),
            [
                {"index": 0, "label": "30 Apr"},
                {"index": 1, "label": "02 May"},
                {"index": 2, "label": "03 May"},
            ],
        )


class StockDetailViewTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            ticker="TEST",
            name="Test Company",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    @patch("stocks.views.fetch_company_intelligence")
    @patch("stocks.views.build_background_stock_period_data")
    @patch("stocks.views.build_initial_stock_period_data")
    def test_stock_detail_renders_compact_chart_without_toggle(
        self,
        build_initial_stock_period_data_mock,
        build_background_stock_period_data_mock,
        fetch_company_intelligence_mock,
    ):
        response = self.client.get(reverse("stocks:stock_detail", args=[self.company.ticker]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="card stock-chart-card stock-primary-card mb-0"')
        self.assertNotContains(response, 'id="chart-toggle"')
        self.assertContains(response, 'id="chart-loading"')
        self.assertContains(response, 'data-payload-url=')
        self.assertContains(response, 'data-background-payload-url=')
        self.assertContains(response, 'data-reports-page-url=')
        self.assertContains(response, 'data-news-page-url=')
        self.assertContains(response, 'data-insider-page-url=')
        self.assertContains(response, "Information and News")
        self.assertContains(response, "Overview")
        self.assertContains(response, "data-empty-overview-label=")
        self.assertNotContains(response, 'official-updates-count')
        self.assertNotContains(response, 'insider-items-count')
        self.assertNotContains(response, 'reports-count')
        build_initial_stock_period_data_mock.assert_not_called()
        build_background_stock_period_data_mock.assert_not_called()
        fetch_company_intelligence_mock.assert_not_called()

    @patch("stocks.views.build_metric_history_payload")
    @patch("stocks.views.build_initial_stock_period_data")
    def test_initial_payload_endpoint_returns_fast_db_backed_data(
        self,
        build_initial_stock_period_data_mock,
        build_metric_history_payload_mock,
    ):
        build_initial_stock_period_data_mock.return_value = {
            "5y": {
                "ohlc": [{"date": "2026-03-27", "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 1000}],
                "tick_positions": [{"index": 0, "label": "Mar"}],
                "change_price": 1.0,
                "change_percent": 1.0,
            }
        }
        build_metric_history_payload_mock.return_value = [
            {
                "date": "2026-03-27",
                "snapshot_kind": "daily",
                "source_currency": "USD",
                "metrics": [{"label": "Trailing P/E", "value": "12.3"}],
            }
        ]

        response = self.client.get(reverse("stocks:stock_detail_payload", args=[self.company.ticker]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("all_data", payload)
        self.assertIn("metric_history", payload)
        self.assertNotIn("company_intelligence", payload)
        self.assertEqual(payload["selected_currency"], "USD")
        build_initial_stock_period_data_mock.assert_called_once()
        build_metric_history_payload_mock.assert_called_once()

    @patch("stocks.views.build_metric_history_payload")
    @patch("stocks.views.fetch_company_intelligence")
    @patch("stocks.views.build_background_stock_period_data")
    def test_background_payload_endpoint_returns_news_and_refreshed_data(
        self,
        build_background_stock_period_data_mock,
        fetch_company_intelligence_mock,
        build_metric_history_payload_mock,
    ):
        build_background_stock_period_data_mock.return_value = {
            "1d": {
                "ohlc": [{"date": "2026-03-27T14:30:00+00:00", "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 1000}],
                "tick_positions": [{"index": 0, "label": "15:30"}],
                "change_price": 1.0,
                "change_percent": 1.0,
            },
            "5y": {
                "ohlc": [{"date": "2026-03-27", "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 1000}],
                "tick_positions": [{"index": 0, "label": "Mar"}],
                "change_price": 1.0,
                "change_percent": 1.0,
            },
        }
        fetch_company_intelligence_mock.return_value = {
            "website": "https://example.com",
            "overview": "Test Company develops enterprise software and cloud services.",
            "metrics": [{"label": "Trailing P/E", "value": "12.3"}],
            "reports": [],
            "official_updates": [],
            "insider_items": [],
        }
        build_metric_history_payload_mock.return_value = []

        response = self.client.get(reverse("stocks:stock_detail_background_payload", args=[self.company.ticker]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("all_data", payload)
        self.assertIn("company_intelligence", payload)
        self.assertIn("metric_history", payload)
        self.assertIn("sections", payload["company_intelligence"])
        self.assertIn("overview", payload["company_intelligence"]["sections"])
        self.assertEqual(
            payload["company_intelligence"]["sections"]["overview"]["items"][0]["summary"],
            "Test Company develops enterprise software and cloud services.",
        )
        self.assertIn("reports", payload["company_intelligence"]["sections"])
        self.assertIn("news", payload["company_intelligence"]["sections"])
        self.assertIn("insider", payload["company_intelligence"]["sections"])
        build_background_stock_period_data_mock.assert_called_once()
        fetch_company_intelligence_mock.assert_called_once()
        build_metric_history_payload_mock.assert_called_once()

    @patch("stocks.views.build_metric_history_payload")
    @patch("stocks.views.fetch_company_intelligence")
    @patch("stocks.views.build_background_stock_period_data")
    def test_background_payload_falls_back_when_intelligence_fetch_fails(
        self,
        build_background_stock_period_data_mock,
        fetch_company_intelligence_mock,
        build_metric_history_payload_mock,
    ):
        build_background_stock_period_data_mock.return_value = {
            "1d": {
                "ohlc": [{"date": "2026-03-27T14:30:00+00:00", "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 1000}],
                "tick_positions": [{"index": 0, "label": "15:30"}],
                "change_price": 1.0,
                "change_percent": 1.0,
            }
        }
        fetch_company_intelligence_mock.side_effect = RuntimeError("fetch failed")
        build_metric_history_payload_mock.return_value = []

        response = self.client.get(reverse("stocks:stock_detail_background_payload", args=[self.company.ticker]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("all_data", payload)
        self.assertIn("company_intelligence", payload)
        self.assertIn("sections", payload["company_intelligence"])
        self.assertEqual(payload["company_intelligence"]["sections"]["overview"]["items"], [])
        self.assertEqual(payload["company_intelligence"]["sections"]["news"]["items"], [])

    def test_intelligence_endpoint_uses_cursor_pagination_with_stable_order(self):
        item_a = CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Older report",
            url="https://example.com/report-1",
            source="Example",
            item_date=date(2026, 3, 20),
        )
        item_b = CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Newest report B",
            url="https://example.com/report-2",
            source="Example",
            item_date=date(2026, 3, 22),
        )
        item_c = CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Newest report C",
            url="https://example.com/report-3",
            source="Example",
            item_date=date(2026, 3, 22),
        )

        first_page = self.client.get(
            reverse("stocks:stock_detail_intelligence_page", args=[self.company.ticker, "reports"]),
            {"limit": 2},
        )
        self.assertEqual(first_page.status_code, 200)
        first_payload = first_page.json()

        self.assertEqual(len(first_payload["items"]), 2)
        self.assertTrue(first_payload["has_more"])
        first_ids = [item["id"] for item in first_payload["items"]]
        self.assertEqual(first_ids, sorted(first_ids, reverse=True))
        self.assertIn(item_b.id, first_ids)
        self.assertIn(item_c.id, first_ids)

        second_page = self.client.get(
            reverse("stocks:stock_detail_intelligence_page", args=[self.company.ticker, "reports"]),
            {"limit": 2, "cursor": first_payload["next_cursor"]},
        )
        self.assertEqual(second_page.status_code, 200)
        second_payload = second_page.json()
        second_ids = [item["id"] for item in second_payload["items"]]

        self.assertIn(item_a.id, second_ids)
        self.assertFalse(set(first_ids) & set(second_ids))


class StoredHistoryTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            ticker="TEST",
            name="Test Company",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    def test_weekly_aggregation_uses_first_open_last_close_and_summed_volume(self):
        rows = [
            {"date": date(2026, 3, 23), "open": 100, "high": 102, "low": 99, "close": 101, "volume": 10},
            {"date": date(2026, 3, 24), "open": 101, "high": 105, "low": 100, "close": 104, "volume": 20},
            {"date": date(2026, 3, 27), "open": 104, "high": 106, "low": 103, "close": 105, "volume": 30},
        ]

        self.assertEqual(
            aggregate_weekly_price_rows(rows),
            [
                {
                    "date": date(2026, 3, 27),
                    "open": 100.0,
                    "high": 106.0,
                    "low": 99.0,
                    "close": 105.0,
                    "volume": 60,
                }
            ],
        )

    def test_price_history_split_keeps_recent_daily_and_older_weekly(self):
        reference_date = date(2026, 3, 29)
        rows = []
        for offset in range(420):
            row_date = reference_date - timedelta(days=offset)
            if row_date.weekday() >= 5:
                continue
            base_value = 100 + offset
            rows.append(
                {
                    "date": row_date,
                    "open": base_value,
                    "high": base_value + 2,
                    "low": base_value - 2,
                    "close": base_value + 1,
                    "volume": 1000 + offset,
                }
            )

        replace_company_price_history(self.company, rows, "SEK", reference_date=reference_date)

        daily_count = StoredPriceBar.objects.filter(
            company=self.company,
            granularity=StoredPriceBar.GRANULARITY_DAILY,
        ).count()
        weekly_count = StoredPriceBar.objects.filter(
            company=self.company,
            granularity=StoredPriceBar.GRANULARITY_WEEKLY,
        ).count()

        self.assertGreater(daily_count, 240)
        self.assertGreater(weekly_count, 5)

        one_year_series = get_company_price_history(self.company, "1y", reference_date=reference_date)
        five_year_series = get_company_price_history(self.company, "5y", reference_date=reference_date)

        self.assertLessEqual(len(one_year_series), daily_count)
        self.assertLessEqual(daily_count - len(one_year_series), 5)
        self.assertGreater(len(five_year_series), weekly_count)
        self.assertTrue(all("volume" in row for row in five_year_series))

    def test_incremental_sync_updates_sync_marker_and_appends_new_rows(self):
        reference_date = timezone.localdate()
        existing_date = reference_date - timedelta(days=2)
        replace_company_price_history(
            self.company,
            [
                {
                    "date": existing_date,
                    "open": 100.0,
                    "high": 102.0,
                    "low": 99.0,
                    "close": 101.0,
                    "volume": 1000,
                }
            ],
            "USD",
            reference_date=reference_date,
        )
        self.assertIsNone(get_price_sync_marker(self.company))

        frame = pd.DataFrame(
            {
                "Open": [101.0, 102.0],
                "High": [103.0, 104.0],
                "Low": [100.0, 101.0],
                "Close": [102.0, 103.0],
                "Volume": [1100, 1200],
            },
            index=pd.DatetimeIndex(
                [
                    pd.Timestamp(existing_date + timedelta(days=1), tz="UTC"),
                    pd.Timestamp(reference_date, tz="UTC"),
                ]
            ),
        )

        class FakeStock:
            fast_info = {"currency": "USD"}

            def __init__(self, history_frame):
                self.history_frame = history_frame

            def history(self, *args, **kwargs):
                if "start" in kwargs:
                    return self.history_frame
                return pd.DataFrame()

        sync_result = sync_company_price_history(self.company, stock=FakeStock(frame))
        marker = StoredPriceSyncMarker.objects.get(company=self.company)

        self.assertEqual(sync_result["sync_mode"], "incremental")
        self.assertEqual(marker.last_bar_date, reference_date)
        self.assertIsNotNone(marker.last_synced_at)
        self.assertEqual(
            StoredPriceBar.objects.filter(
                company=self.company,
                granularity=StoredPriceBar.GRANULARITY_DAILY,
                bar_date=reference_date,
            ).count(),
            1,
        )

    def test_metric_snapshots_keep_seven_daily_and_roll_older_into_weekly(self):
        reference_date = date(2026, 3, 29)
        for offset in range(10):
            persist_metric_snapshot(
                self.company,
                {
                    "trailingPE": 10 + offset,
                    "marketCap": 1_000_000 + offset,
                    "dividendYield": 0.02 + (offset / 1000),
                },
                "SEK",
                snapshot_date=reference_date - timedelta(days=offset),
            )

        daily_count = StoredMetricSnapshot.objects.filter(
            company=self.company,
            snapshot_kind=StoredMetricSnapshot.SNAPSHOT_DAILY,
        ).count()
        weekly_count = StoredMetricSnapshot.objects.filter(
            company=self.company,
            snapshot_kind=StoredMetricSnapshot.SNAPSHOT_WEEKLY,
        ).count()

        self.assertEqual(daily_count, 7)
        self.assertGreaterEqual(weekly_count, 1)

    def test_metric_history_payload_orders_latest_first(self):
        persist_metric_snapshot(
            self.company,
            {"trailingPE": 11.25, "marketCap": 1_200_000_000},
            "SEK",
            snapshot_date=date(2026, 3, 28),
        )
        persist_metric_snapshot(
            self.company,
            {"trailingPE": 12.25, "marketCap": 1_300_000_000},
            "SEK",
            snapshot_date=date(2026, 3, 29),
        )

        payload = build_metric_history_payload(self.company)

        self.assertEqual(payload[0]["date"], "2026-03-29")
        self.assertEqual(payload[1]["date"], "2026-03-28")
        self.assertTrue(any(metric["label"] == "Trailing P/E" for metric in payload[0]["metrics"]))


class StockAISummaryReportReuseTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            ticker="TEST",
            name="Test Company",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            title="Q1 report",
            url="https://example.com/q1-report",
            source="Company website",
            item_date=date(2026, 4, 20),
            report_summary={
                "summary": "Revenue and margin improved while guidance stayed intact.",
                "period": "Q1 2026",
                "revenue": "",
                "revenue_growth": "Revenue grew 12 percent.",
                "gross_margin": "",
                "ebit": "",
                "ebit_margin": "EBIT margin improved.",
                "net_income": "",
                "eps": "",
                "cash": "Cash generation stayed healthy.",
                "debt": "",
                "free_cash_flow": "",
                "guidance": "Guidance unchanged.",
                "capex": "",
                "order_backlog": "",
                "customer_concentration": "",
                "management_tone": "constructive",
                "red_flags": [],
                "why_it_matters_5_20d": ["Guidance support matters for the next quarter setup."],
                "why_it_matters_long_term": [],
                "special_situations": [],
            },
            report_excerpt="Revenue grew 12 percent. EBIT margin improved.",
            report_summary_generated_at=timezone.now(),
        )

    @patch("stocks.services.ai_context.converted_quote_for_company")
    def test_stock_summary_payload_reuses_report_summary(self, converted_quote_mock):
        converted_quote_mock.return_value = {"current_price": "101.25"}

        payload = build_stock_summary_payload(self.company, "USD")

        self.assertEqual(payload["recent_intelligence"]["reports"][0]["report_summary"]["period"], "Q1 2026")
        self.assertIn("Revenue and margin improved", payload["ai_summary"])
