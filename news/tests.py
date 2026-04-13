from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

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
        self.assertTrue(_is_generic_item_title("Next »"))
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
                <th>Närstående</th><th>Karaktär</th><th>Instrumentnamn</th><th>Instrumenttyp</th>
                <th>ISIN</th><th>Transaktionsdatum</th><th>Volym</th><th>Volymsenhet</th>
                <th>Pris</th><th>Valuta</th><th>Status</th><th>Detaljer</th>
            </tr>
            <tr>
                <td>2026-02-23</td><td>Evolution AB (publ)</td><td>Jens Von Bahr</td><td>Styrelseordförande</td>
                <td>Ja</td><td>Pantsättning</td><td>Evolution AB</td><td>Aktie</td>
                <td>SE0012673267</td><td>2026-02-19</td><td>13 539 476</td><td>Antal</td>
                <td>0,00</td><td>SEK</td><td></td>
                <td><a href="/Publiceringsklient/sv-SE/Rapportsammanstallning/Index/A003W403-1?sokfunktion=Insyn">Anmälan</a></td>
            </tr>
            <tr>
                <td>2026-02-23</td><td>Another Issuer AB</td><td>Wrong Person</td><td>Styrelseledamot</td>
                <td></td><td>Förvärv</td><td>Another</td><td>Aktie</td><td>SE0000000000</td>
                <td>2026-02-19</td><td>10</td><td>Antal</td><td>10,00</td><td>SEK</td><td></td>
                <td><a href="/wrong">Anmälan</a></td>
            </tr>
        </table>
        """

        with patch("news.company_intelligence.regulatory_sources.request_get") as request_mock:
            request_mock.return_value = SimpleNamespace(text=html)
            payload = fetch_fi_pdmr_items(company, profile=profile)

        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["source"], "FI PDMR")
        self.assertEqual(payload[0]["date"], "2026-02-19")
        self.assertEqual(payload[0]["form"], "Styrelseordförande")
        self.assertIn("Jens Von Bahr", payload[0]["title"])
        self.assertIn("Pantsättning", payload[0]["title"])
        self.assertTrue(payload[0]["url"].startswith("https://marknadssok.fi.se/"))
