from types import SimpleNamespace
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from news.global_intelligence.fetcher import refresh_global_intelligence_if_stale
from news.company_intelligence.refresh import fetch_company_intelligence
from news.company_intelligence.storage import create_company_intelligence_items
from news.models import CompanyIntelligenceItem, GlobalIntelligenceItem
from search.models import Company
from ai_chat.services.intelligence_item_ai.store import ensure_intelligence_item_summaries
from ai_chat.services.report_summary_ai.prompts import CURRENT_REPORT_SUMMARY_SCHEMA_VERSION
from ai_chat.services.report_summary_ai.store import ensure_report_summaries
from .services import (
    _company_names_match,
    _extract_page_items,
    _extract_title_publication_date,
    _format_metric_value,
    _is_generic_item_title,
    fetch_fi_pdmr_items,
    fetch_sec_filing_items,
)


class MetricFormattingTests(SimpleTestCase):
    def test_dividend_yield_handles_ratio_and_percent_inputs(self):
        self.assertEqual(_format_metric_value("Dividend Yield", 0.0237), "2.37%")
        self.assertEqual(_format_metric_value("Dividend Yield", 2.37), "2.37%")


class PublicationDateExtractionTests(SimpleTestCase):
    def test_title_prefix_date_is_moved_into_date_field(self):
        date_value, title = _extract_title_publication_date(
            "7/10/25 Evolution launches Crazy Time in Connecticut",
        )

        self.assertEqual(date_value, "2025-10-07")
        self.assertEqual(title, "Evolution launches Crazy Time in Connecticut")

    def test_existing_date_is_preserved_when_title_contains_prefix(self):
        date_value, title = _extract_title_publication_date(
            "2026-02-23 Evolution publishes annual report",
            fallback_date="2026-02-24",
        )

        self.assertEqual(date_value, "2026-02-24")
        self.assertEqual(title, "Evolution publishes annual report")

    def test_published_prefix_is_removed_from_title(self):
        date_value, title = _extract_title_publication_date(
            "Published: 5/02/26 Evolution: Year-end report January-December 2025",
        )

        self.assertEqual(date_value, "2026-02-05")
        self.assertEqual(title, "Evolution: Year-end report January-December 2025")


class PageItemExtractionTests(SimpleTestCase):
    def test_page_item_uses_date_badge_from_card_container(self):
        html = """
        <div class="news-card">
            <span class="news-card-date">5/02/26</span>
            <div class="news-card-content">
                <a href="https://example.com/report.pdf">Evolution: Year-end report January-December 2025</a>
            </div>
        </div>
        """

        payload = _extract_page_items("https://example.com/investors/reports/", html)

        self.assertEqual(len(payload["reports"]), 1)
        self.assertEqual(payload["reports"][0]["date"], "2026-02-05")
        self.assertEqual(payload["reports"][0]["title"], "Evolution: Year-end report January-December 2025")

    def test_page_item_uses_published_date_inside_anchor(self):
        html = """
        <a class="investor-card" href="https://example.com/report.pdf" target="_blank">
            <span class="investor-date">Published: 1/04/26</span>
            <div class="investor-card-content mt-2">
                <p><strong>Evolution - Annual Report 2025</strong></p>
            </div>
        </a>
        """

        payload = _extract_page_items("https://example.com/investors/", html)

        self.assertEqual(len(payload["reports"]), 1)
        self.assertEqual(payload["reports"][0]["date"], "2026-04-01")
        self.assertEqual(payload["reports"][0]["title"], "Evolution - Annual Report 2025")


class CompanyMatchTests(SimpleTestCase):
    def test_company_name_match_accepts_suffix_variations(self):
        self.assertTrue(_company_names_match("Evolution", "Evolution AB"))

    def test_company_name_match_rejects_different_company(self):
        self.assertFalse(_company_names_match("Evolution", "Evotec SE"))


class GenericItemTitleTests(SimpleTestCase):
    def test_generic_item_title_rejects_navigation_labels(self):
        self.assertTrue(_is_generic_item_title("Investor News"))
        self.assertTrue(_is_generic_item_title("SV"))
        self.assertTrue(_is_generic_item_title("Regulatory"))
        self.assertTrue(_is_generic_item_title("Next Â»"))
        self.assertTrue(_is_generic_item_title("Manage services"))
        self.assertTrue(_is_generic_item_title("Manage vendors"))
        self.assertTrue(_is_generic_item_title("2026"))
        self.assertTrue(_is_generic_item_title("View preferences"))
        self.assertTrue(_is_generic_item_title("{title}"))
        self.assertTrue(_is_generic_item_title("Company News"))

    def test_generic_item_title_keeps_real_headline(self):
        self.assertFalse(_is_generic_item_title("Evolution publishes annual report 2025"))


class SecFilingFilteringTests(SimpleTestCase):
    def test_sec_filings_are_skipped_for_mismatched_company_name(self):
        cache.clear()
        company = SimpleNamespace(pk=1, ticker="EVO", name="Evolution")
        profile = {"shortName": "Evolution AB"}

        with patch(
            "news.company_intelligence.regulatory_sources.get_sec_ticker_map",
            return_value={"EVO": {"cik": "0001412558", "title": "Evotec SE"}},
        ), patch("news.company_intelligence.regulatory_sources.request_get") as request_mock:
            payload = fetch_sec_filing_items(company, profile=profile)

        self.assertEqual(payload, {"reports": [], "updates": [], "insider": []})
        request_mock.assert_not_called()


class SwedishInsiderSourceTests(SimpleTestCase):
    def test_fi_pdmr_results_are_parsed_for_swedish_issuers(self):
        cache.clear()
        company = SimpleNamespace(
            pk=5,
            ticker="EVO",
            name="Evolution",
            market="Nasdaq Stockholm",
            country="Sweden",
        )
        profile = {"shortName": "Evolution AB"}
        html = """
        <table>
            <tr>
                <th>Publiceringsdatum</th><th>Emittent</th><th>Person</th><th>Befattning</th>
                <th>NÃ¤rstÃ¥ende</th><th>KaraktÃ¤r</th><th>Instrumentnamn</th><th>Instrumenttyp</th>
                <th>ISIN</th><th>Transaktionsdatum</th><th>Volym</th><th>Volymsenhet</th>
                <th>Pris</th><th>Valuta</th><th>Status</th><th>Detaljer</th>
            </tr>
            <tr>
                <td>2026-02-23</td><td>Evolution AB (publ)</td><td>Jens Von Bahr</td><td>StyrelseordfÃ¶rande</td>
                <td>Ja</td><td>PantsÃ¤ttning</td><td>Evolution AB</td><td>Aktie</td>
                <td>SE0012673267</td><td>2026-02-19</td><td>13 539 476</td><td>Antal</td>
                <td>0,00</td><td>SEK</td><td></td>
                <td><a href="/Publiceringsklient/sv-SE/Rapportsammanstallning/Index/A003W403-1?sokfunktion=Insyn">AnmÃ¤lan</a></td>
            </tr>
            <tr>
                <td>2026-02-23</td><td>Another Issuer AB</td><td>Wrong Person</td><td>Styrelseledamot</td>
                <td></td><td>FÃ¶rvÃ¤rv</td><td>Another</td><td>Aktie</td><td>SE0000000000</td>
                <td>2026-02-19</td><td>10</td><td>Antal</td><td>10,00</td><td>SEK</td><td></td>
                <td><a href="/wrong">AnmÃ¤lan</a></td>
            </tr>
        </table>
        """

        with patch("news.company_intelligence.regulatory_sources.request_get") as request_mock:
            request_mock.return_value = SimpleNamespace(text=html)
            payload = fetch_fi_pdmr_items(company, profile=profile)

        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["source"], "FI PDMR")
        self.assertEqual(payload[0]["date"], "2026-02-19")
        self.assertEqual(payload[0]["form"], "StyrelseordfÃ¶rande")
        self.assertIn("Jens Von Bahr", payload[0]["title"])
        self.assertIn("PantsÃ¤ttning", payload[0]["title"])
        self.assertTrue(payload[0]["url"].startswith("https://marknadssok.fi.se/"))


class GlobalIntelligencePageTests(TestCase):
    def test_global_intelligence_endpoint_orders_newest_first_with_cursor(self):
        GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MARKET,
            title="Oldest",
            url="https://example.com/oldest",
            source="Reuters",
            item_date="2026-04-01",
        )
        GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MARKET,
            title="Middle",
            url="https://example.com/middle",
            source="Reuters",
            item_date="2026-04-05",
        )
        GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MARKET,
            title="Newest",
            url="https://example.com/newest",
            source="Reuters",
            item_date="2026-04-10",
        )

        first = self.client.get(reverse("global_intelligence_page"), {"limit": 2})
        self.assertEqual(first.status_code, 200)
        first_payload = first.json()
        first_titles = [item["title"] for item in first_payload["items"]]
        self.assertEqual(first_titles, ["Newest", "Middle"])
        self.assertTrue(first_payload["has_more"])
        self.assertTrue(first_payload["next_cursor"])

        second = self.client.get(
            reverse("global_intelligence_page"),
            {"limit": 2, "cursor": first_payload["next_cursor"]},
        )
        self.assertEqual(second.status_code, 200)
        second_payload = second.json()
        second_titles = [item["title"] for item in second_payload["items"]]
        self.assertEqual(second_titles, ["Oldest"])
        self.assertFalse(second_payload["has_more"])


class GlobalIntelligenceRefreshTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_refresh_if_stale_skips_network_when_recent_data_exists(self):
        item = GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MACRO,
            title="Recent macro item",
            url="https://example.com/recent-macro",
            source="ECB",
            item_date="2026-04-10",
        )
        item.last_seen_at = timezone.now()
        item.save(update_fields=["last_seen_at"])

        with patch("news.global_intelligence.fetcher.refresh_global_intelligence") as refresh_mock:
            result = refresh_global_intelligence_if_stale()

        self.assertFalse(result["refreshed"])
        self.assertEqual(result["reason"], "fresh")
        refresh_mock.assert_not_called()

    def test_refresh_if_stale_force_true_bypasses_staleness_check(self):
        item = GlobalIntelligenceItem.objects.create(
            category=GlobalIntelligenceItem.CATEGORY_MARKET,
            title="Recent market item",
            url="https://example.com/recent-market",
            source="DI",
            item_date="2026-04-10",
        )
        item.last_seen_at = timezone.now()
        item.save(update_fields=["last_seen_at"])

        with patch("news.global_intelligence.fetcher.refresh_global_intelligence", return_value=5) as refresh_mock:
            result = refresh_global_intelligence_if_stale(force=True)

        self.assertTrue(result["refreshed"])
        self.assertEqual(result["reason"], "updated")
        self.assertEqual(result["updated_rows"], 5)
        refresh_mock.assert_called_once()


class CompanyIntelligenceRefreshFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(
            ticker="EVO",
            name="Evolution AB",
            sector="Gaming",
            market="Nasdaq Stockholm",
            country="Sweden",
            website="https://example.com",
        )

    def test_create_items_skips_existing_url_without_updating_existing_row(self):
        existing = CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Original title",
            url="https://example.com/existing-news",
            source="Company website",
            item_date="2026-04-20",
            ai_summary="Already summarized.",
        )
        created = create_company_intelligence_items(
            self.company,
            CompanyIntelligenceItem.CATEGORY_NEWS,
            [
                {
                    "title": "Changed title",
                    "url": "https://example.com/existing-news",
                    "source": "Company website",
                    "date": "2026-04-22",
                },
                {
                    "title": "New title",
                    "url": "https://example.com/new-news",
                    "source": "Company website",
                    "date": "2026-04-23",
                },
            ],
        )

        existing.refresh_from_db()
        self.assertEqual(existing.title, "Original title")
        self.assertEqual(existing.item_date.isoformat(), "2026-04-20")
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].url, "https://example.com/new-news")

    @patch("news.company_intelligence.refresh.summarize_insider_rows")
    @patch("news.company_intelligence.refresh.summarize_report_rows")
    @patch("news.company_intelligence.refresh.summarize_news_rows")
    @patch("news.company_intelligence.refresh.fetch_pdmr_items", return_value=[])
    @patch("news.company_intelligence.refresh.fetch_sec_filing_items", return_value={"reports": [], "updates": [], "insider": []})
    @patch("news.company_intelligence.refresh.fetch_company_site_intelligence")
    @patch("news.company_intelligence.refresh.persist_metric_snapshot")
    @patch("news.company_intelligence.refresh.fetch_ticker_profile")
    def test_refresh_creates_only_new_rows_and_summarizes_new_rows(
        self,
        fetch_profile_mock,
        _persist_metric_snapshot_mock,
        fetch_site_mock,
        _fetch_sec_mock,
        _fetch_pdmr_mock,
        summarize_news_mock,
        summarize_report_mock,
        summarize_insider_mock,
    ):
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Existing news",
            url="https://example.com/existing-news",
            source="Company website",
            item_date="2026-04-20",
        )
        fetch_profile_mock.return_value = {
            "symbol": "EVO.ST",
            "shortName": "Evolution AB",
            "website": "https://example.com",
            "currency": "SEK",
            "business_summary": "Evolution develops casino games.",
            "metrics": {},
        }
        fetch_site_mock.return_value = {
            "reports": [
                {
                    "title": "New Q1 report",
                    "url": "https://example.com/q1-report.pdf",
                    "source": "Company website",
                    "date": "2026-04-23",
                }
            ],
            "updates": [
                {
                    "title": "Existing news changed",
                    "url": "https://example.com/existing-news",
                    "source": "Company website",
                    "date": "2026-04-23",
                },
                {
                    "title": "New company update",
                    "url": "https://example.com/new-update",
                    "source": "Company website",
                    "date": "2026-04-23",
                },
            ],
            "feeds": [],
        }

        payload = fetch_company_intelligence(self.company, force=True)

        self.company.refresh_from_db()
        self.assertTrue(self.company.last_intelligence_check_at)
        self.assertEqual(
            CompanyIntelligenceItem.objects.filter(company=self.company, category=CompanyIntelligenceItem.CATEGORY_NEWS).count(),
            2,
        )
        self.assertEqual(
            CompanyIntelligenceItem.objects.filter(company=self.company, category=CompanyIntelligenceItem.CATEGORY_REPORTS).count(),
            1,
        )
        summarize_news_mock.assert_called_once()
        summarize_report_mock.assert_called_once()
        summarize_insider_mock.assert_called_once()
        self.assertEqual(len(summarize_news_mock.call_args.args[0]), 1)
        self.assertEqual(len(summarize_report_mock.call_args.args[0]), 1)
        self.assertIn("official_updates", payload)

    @patch("news.company_intelligence.refresh.fetch_ticker_profile")
    def test_refresh_uses_db_when_recently_checked(self, fetch_profile_mock):
        fetch_profile_mock.return_value = {
            "symbol": "EVO.ST",
            "shortName": "Evolution AB",
            "website": "https://example.com",
            "currency": "SEK",
            "business_summary": "Stored profile.",
            "metrics": {},
        }
        self.company.last_intelligence_check_at = timezone.now()
        self.company.save(update_fields=["last_intelligence_check_at"])
        CompanyIntelligenceItem.objects.create(
            company=self.company,
            category=CompanyIntelligenceItem.CATEGORY_NEWS,
            title="Stored news",
            url="https://example.com/stored-news",
            source="Company website",
            item_date="2026-04-20",
        )

        payload = fetch_company_intelligence(self.company)

        fetch_profile_mock.assert_called_once()
        args, kwargs = fetch_profile_mock.call_args
        self.assertEqual(args[0], self.company)
        self.assertFalse(kwargs.get("allow_network", True))
        self.assertEqual(payload["official_updates"][0]["title"], "Stored news")


class ReportSummaryIngestionTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            ticker="EVO",
            name="Evolution AB",
            sector="Gaming",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    @patch("ai_chat.services.report_summary_ai.service.openai_chat_completion")
    @patch("ai_chat.services.report_summary_ai.extract.request_get")
    def test_report_summaries_are_persisted_on_report_rows(self, request_get_mock, openai_chat_completion_mock):
        row = self.company.intelligence_items.create(
            category="reports",
            title="Evolution Q1 2026 Report",
            url="https://example.com/evo-q1-2026.html",
            source="Company website",
            item_date="2026-04-20",
        )
        request_get_mock.return_value = SimpleNamespace(
            text=(
                "<html><body>"
                "<h1>Evolution Q1 2026 Report</h1>"
                "<p>Revenue increased 18 percent year over year.</p>"
                "<p>EBIT margin improved to 32 percent.</p>"
                "<p>Guidance was maintained for the full year.</p>"
                "</body></html>"
            ),
            content=b"",
            headers={"Content-Type": "text/html"},
        )
        openai_chat_completion_mock.return_value = {
            "answer": """
            {
              "summary": "Revenue and margin improved while guidance was maintained.",
              "period": "Q1 2026",
              "revenue": "Revenue increased 18 percent year over year.",
              "revenue_growth": "Revenue increased 18 percent year over year.",
              "gross_margin": "",
              "ebit": "",
              "ebit_margin": "EBIT margin improved to 32 percent.",
              "net_income": "",
              "eps": "",
              "cash": "Cash generation remained solid.",
              "debt": "",
              "free_cash_flow": "",
              "guidance": "Guidance was maintained for the full year.",
              "capex": "",
              "order_backlog": "",
              "customer_concentration": "",
              "management_tone": "constructive",
              "red_flags": ["No major softness was highlighted."],
              "why_it_matters_5_20d": ["Maintained guidance supports the near-term thesis."],
              "why_it_matters_long_term": ["Sustained margin supports the long-term quality case."],
              "special_situations": []
            }
            """,
            "model": "gpt-test",
        }

        updated = ensure_report_summaries(self.company)
        row.refresh_from_db()

        self.assertEqual(updated, 1)
        self.assertEqual(row.report_summary["period"], "Q1 2026")
        self.assertIn("Revenue and margin improved", row.report_summary["summary"])
        self.assertEqual(row.report_summary_schema_version, CURRENT_REPORT_SUMMARY_SCHEMA_VERSION)
        self.assertTrue(row.report_summary_generated_at)
        self.assertTrue(row.report_excerpt)

    @patch("ai_chat.services.report_summary_ai.store.build_report_summary_payload")
    def test_report_summary_pass_is_capped_per_run(self, build_report_summary_payload_mock):
        newer = self.company.intelligence_items.create(
            category="reports",
            title="Newer report",
            url="https://example.com/newer-report",
            source="Company website",
            item_date="2026-04-21",
        )
        older = self.company.intelligence_items.create(
            category="reports",
            title="Older report",
            url="https://example.com/older-report",
            source="Company website",
            item_date="2026-04-20",
        )
        build_report_summary_payload_mock.return_value = {
            "excerpt": "excerpt",
            "summary": {
                "schema_version": CURRENT_REPORT_SUMMARY_SCHEMA_VERSION,
                "summary": "summary",
                "period": "Q1 2026",
                "revenue": "",
                "revenue_growth": "",
                "gross_margin": "",
                "ebit": "",
                "ebit_margin": "",
                "net_income": "",
                "eps": "",
                "cash": "",
                "debt": "",
                "free_cash_flow": "",
                "guidance": "",
                "capex": "",
                "order_backlog": "",
                "customer_concentration": "",
                "management_tone": "neutral",
                "red_flags": [],
                "why_it_matters_5_20d": ["summary"],
                "why_it_matters_long_term": [],
                "special_situations": [],
            },
        }

        updated = ensure_report_summaries(self.company, max_reports=1)
        newer.refresh_from_db()
        older.refresh_from_db()

        self.assertEqual(updated, 1)
        self.assertTrue(newer.report_summary_generated_at)
        self.assertFalse(bool(older.report_summary_generated_at))

    @patch("ai_chat.services.report_summary_ai.store.build_report_summary_payload")
    def test_existing_report_summary_is_reused_even_if_row_updated_at_is_newer(self, build_report_summary_payload_mock):
        row = self.company.intelligence_items.create(
            category="reports",
            title="Cached report",
            url="https://example.com/cached-report",
            source="Company website",
            item_date="2026-04-22",
            report_summary={"summary": "Already summarized."},
            report_summary_schema_version=CURRENT_REPORT_SUMMARY_SCHEMA_VERSION,
            report_summary_generated_at=timezone.now(),
        )
        self.company.intelligence_items.filter(pk=row.pk).update(
            updated_at=row.report_summary_generated_at + timedelta(minutes=5),
        )

        updated = ensure_report_summaries(self.company)

        self.assertEqual(updated, 0)
        build_report_summary_payload_mock.assert_not_called()

    @patch("ai_chat.services.report_summary_ai.store.build_report_summary_payload")
    def test_old_report_summary_schema_version_is_regenerated(self, build_report_summary_payload_mock):
        self.company.intelligence_items.create(
            category="reports",
            title="Old schema report",
            url="https://example.com/old-schema-report",
            source="Company website",
            item_date="2026-04-22",
            report_summary={"summary": "Old schema summary."},
            report_summary_schema_version=0,
            report_summary_generated_at=timezone.now(),
        )
        build_report_summary_payload_mock.return_value = {
            "excerpt": "excerpt",
            "summary": {
                "schema_version": CURRENT_REPORT_SUMMARY_SCHEMA_VERSION,
                "summary": "New schema summary.",
                "period": "Q1 2026",
                "revenue": "",
                "revenue_growth": "",
                "gross_margin": "",
                "ebit": "",
                "ebit_margin": "",
                "net_income": "",
                "eps": "",
                "cash": "",
                "debt": "",
                "free_cash_flow": "",
                "guidance": "",
                "capex": "",
                "order_backlog": "",
                "customer_concentration": "",
                "management_tone": "neutral",
                "red_flags": [],
                "why_it_matters_5_20d": ["New schema summary."],
                "why_it_matters_long_term": [],
                "special_situations": [],
            },
        }

        updated = ensure_report_summaries(self.company)
        row = self.company.intelligence_items.get(url="https://example.com/old-schema-report")

        self.assertEqual(updated, 1)
        self.assertEqual(row.report_summary["period"], "Q1 2026")
        self.assertEqual(row.report_summary_schema_version, CURRENT_REPORT_SUMMARY_SCHEMA_VERSION)


class IntelligenceItemSummaryTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            ticker="EVO",
            name="Evolution AB",
            sector="Gaming",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    @patch("ai_chat.services.intelligence_item_ai.store.build_intelligence_item_summary_payload")
    def test_missing_company_news_summary_fields_are_persisted(self, build_summary_mock):
        row = self.company.intelligence_items.create(
            category="news",
            title="Evolution launches new live casino title",
            url="https://example.com/evo-launch",
            source="Company website",
            item_date="2026-04-25",
        )
        build_summary_mock.return_value = {
            "summary": "Evolution launched a new live casino title.",
            "why_it_matters": "A product launch can support near-term revenue sentiment.",
            "direction": "positive",
            "horizon_relevance_5_20d": "medium",
        }

        updated = ensure_intelligence_item_summaries(self.company, categories=["news"], max_items=1)
        row.refresh_from_db()

        self.assertEqual(updated, 1)
        self.assertEqual(row.ai_summary, "Evolution launched a new live casino title.")
        self.assertEqual(row.ai_direction, "positive")
        self.assertEqual(row.ai_horizon_relevance, "medium")
        self.assertTrue(row.ai_summary_generated_at)

    @patch("ai_chat.services.intelligence_item_ai.store.build_intelligence_item_summary_payload")
    def test_existing_company_news_summary_fields_are_reused(self, build_summary_mock):
        row = self.company.intelligence_items.create(
            category="news",
            title="Cached news",
            url="https://example.com/cached-news",
            source="Company website",
            item_date="2026-04-25",
            ai_summary="Already summarized.",
            ai_why_it_matters="Already explained.",
            ai_direction="neutral",
            ai_horizon_relevance="low",
            ai_summary_generated_at=timezone.now(),
        )

        updated = ensure_intelligence_item_summaries(self.company, categories=["news"], max_items=1)
        row.refresh_from_db()

        self.assertEqual(updated, 0)
        self.assertEqual(row.ai_summary, "Already summarized.")
        build_summary_mock.assert_not_called()
