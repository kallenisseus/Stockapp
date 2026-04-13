from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from search.models import Company

from .models import UserWatchlist
from .services import DEFAULT_WATCHLIST_SIZE


class LoginViewTests(TestCase):
    def test_login_view_is_not_cacheable(self):
        response = self.client.get(reverse("account_login"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("no-cache", response.headers["Cache-Control"])
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_login_post_with_csrf_still_succeeds(self):
        user_model = get_user_model()
        user_model.objects.create_user(username="tester", password="secret-pass-123")

        client = Client(enforce_csrf_checks=True)
        login_url = reverse("account_login")
        response = client.get(login_url)
        csrf_token = response.cookies["csrftoken"].value

        post_response = client.post(
            login_url,
            {
                "login": "tester",
                "password": "secret-pass-123",
                "csrfmiddlewaretoken": csrf_token,
            },
        )

        self.assertEqual(post_response.status_code, 302)


class WatchlistBehaviorTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="watcher", password="secret-pass-123")
        self.client.login(username="watcher", password="secret-pass-123")
        self.profile_url = reverse("users:profile")

    def _create_company(self, ticker_suffix):
        return Company.objects.create(
            ticker=f"T{ticker_suffix}",
            name=f"Test Company {ticker_suffix}",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    def test_profile_page_does_not_auto_fill_watchlist(self):
        response = self.client.get(self.profile_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(UserWatchlist.objects.filter(user=self.user).count(), 0)

    def test_home_page_does_not_auto_fill_watchlist(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(UserWatchlist.objects.filter(user=self.user).count(), 0)

    def test_removing_stock_does_not_auto_add_replacement(self):
        companies = [self._create_company(index) for index in range(3)]
        for company in companies:
            UserWatchlist.objects.create(user=self.user, company=company)

        response = self.client.post(
            self.profile_url,
            {
                "action": "remove_watchlist",
                "company_id": companies[0].id,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(UserWatchlist.objects.filter(user=self.user).count(), 2)

        self.client.get(self.profile_url)
        self.assertEqual(UserWatchlist.objects.filter(user=self.user).count(), 2)

    def test_watchlist_cannot_exceed_max_size(self):
        companies = [self._create_company(index) for index in range(DEFAULT_WATCHLIST_SIZE + 1)]
        for company in companies[:DEFAULT_WATCHLIST_SIZE]:
            UserWatchlist.objects.create(user=self.user, company=company)

        response = self.client.post(
            self.profile_url,
            {
                "action": "add_watchlist",
                "ticker": companies[-1].ticker,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            UserWatchlist.objects.filter(user=self.user).count(),
            DEFAULT_WATCHLIST_SIZE,
        )
        self.assertContains(response, f"at most {DEFAULT_WATCHLIST_SIZE} stocks")
