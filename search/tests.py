from django.test import TestCase
from django.urls import reverse

from .models import Company
from .views import company_search_results


class SearchSuggestionTests(TestCase):
    def setUp(self):
        Company.objects.create(
            ticker="AAPL",
            name="Apple Inc",
            sector="Technology",
            market="NASDAQ",
            country="United States",
        )
        Company.objects.create(
            ticker="AAK",
            name="AAK AB",
            sector="Food",
            market="Nasdaq Stockholm",
            country="Sweden",
        )
        Company.objects.create(
            ticker="ZAPL",
            name="Zap Labs",
            sector="Technology",
            market="NASDAQ",
            country="United States",
        )

    def test_company_search_results_prioritize_prefix_matches(self):
        query, results = company_search_results("aa")

        self.assertEqual(query, "aa")
        self.assertEqual([company.ticker for company in results[:2]], ["AAK", "AAPL"])

    def test_watchlist_suggestions_endpoint_returns_button_markup(self):
        response = self.client.get(
            reverse("watchlist_suggestions"),
            {"q": "aap"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("data-watchlist-suggestion", payload["results_html"])
        self.assertIn("AAPL", payload["results_html"])
