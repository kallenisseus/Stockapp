from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from news.global_intelligence.fetcher import refresh_global_intelligence_if_stale
from news.models import GlobalIntelligenceItem
from search.models import Company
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
              "reported_period": "Q1 2026",
              "revenue_growth": "Revenue increased 18 percent year over year.",
              "ebit_margin": "EBIT margin improved to 32 percent.",
              "guidance_change": "Guidance was maintained for the full year.",
              "key_segment_highlights": ["Live casino demand remained strong."],
              "risks_softness": ["No major softness was highlighted."],
              "capital_return_debt_cash_comments": "Cash generation remained solid.",
              "management_tone": "constructive",
              "why_it_matters_5_20d": ["Maintained guidance supports the near-term thesis."]
            }
            """,
            "model": "gpt-test",
        }

        updated = ensure_report_summaries(self.company)
        row.refresh_from_db()

        self.assertEqual(updated, 1)
        self.assertEqual(row.report_summary["reported_period"], "Q1 2026")
        self.assertIn("Revenue and margin improved", row.report_summary["summary"])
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
                "summary": "summary",
                "reported_period": "Q1 2026",
                "revenue_growth": "",
                "ebit_margin": "",
                "guidance_change": "",
                "key_segment_highlights": [],
                "risks_softness": [],
                "capital_return_debt_cash_comments": "",
                "management_tone": "neutral",
                "why_it_matters_5_20d": ["summary"],
            },
        }

        updated = ensure_report_summaries(self.company, max_reports=1)
        newer.refresh_from_db()
        older.refresh_from_db()

        self.assertEqual(updated, 1)
        self.assertTrue(newer.report_summary_generated_at)
        self.assertFalse(bool(older.report_summary_generated_at))
