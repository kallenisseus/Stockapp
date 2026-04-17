from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from search.models import Company
from users.models import PaperPortfolio, PaperPosition, PaperTransaction
from users.portfolio import (
    PortfolioError,
    build_chart_markers,
    build_portfolio_summary,
    execute_buy,
    execute_sell,
    fetch_transaction_page,
    get_or_create_portfolio,
)


class PaperPortfolioServiceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="paper-user", password="secret-pass-123")
        self.company = Company.objects.create(
            ticker="TEST",
            name="Test Company",
            sector="Tech",
            market="Nasdaq Stockholm",
            country="Sweden",
        )

    def test_budget_initialization_creates_default_portfolio_and_reset_ledger(self):
        portfolio = get_or_create_portfolio(self.user)

        self.assertEqual(portfolio.total_budget, Decimal("100000.00"))
        self.assertEqual(portfolio.available_cash, Decimal("100000.00"))
        self.assertEqual(
            PaperTransaction.objects.filter(
                portfolio=portfolio,
                transaction_type=PaperTransaction.TYPE_RESET,
            ).count(),
            1,
        )

    @patch("users.portfolio.raw_quote_for_company")
    def test_buy_validation_blocks_spending_more_than_available_cash(self, raw_quote_for_company_mock):
        raw_quote_for_company_mock.return_value = {
            "current_price": 10.0,
            "source_currency": "USD",
        }
        portfolio = get_or_create_portfolio(self.user)
        portfolio.total_budget = Decimal("100.00")
        portfolio.available_cash = Decimal("100.00")
        portfolio.save(update_fields=["total_budget", "available_cash"])

        with self.assertRaises(PortfolioError):
            execute_buy(self.user, self.company, amount="250")

    @patch("users.portfolio.raw_quote_for_company")
    def test_average_cost_and_cash_update_across_multiple_buys(self, raw_quote_for_company_mock):
        raw_quote_for_company_mock.side_effect = [
            {"current_price": 10.0, "source_currency": "USD"},
            {"current_price": 20.0, "source_currency": "USD"},
        ]

        execute_buy(self.user, self.company, amount="100")
        execute_buy(self.user, self.company, amount="200")

        portfolio = PaperPortfolio.objects.get(user=self.user)
        position = PaperPosition.objects.get(portfolio=portfolio, company=self.company)

        self.assertEqual(portfolio.available_cash, Decimal("99700.00"))
        self.assertEqual(position.quantity, Decimal("20.000000"))
        self.assertEqual(position.average_cost, Decimal("15.0000"))

    @patch("users.portfolio.raw_quote_for_company")
    def test_sell_validation_blocks_more_than_current_position(self, raw_quote_for_company_mock):
        raw_quote_for_company_mock.return_value = {"current_price": 10.0, "source_currency": "USD"}
        execute_buy(self.user, self.company, amount="100")

        with self.assertRaises(PortfolioError):
            execute_sell(self.user, self.company, quantity="11")

    @patch("users.portfolio.raw_quote_for_company")
    def test_sell_updates_cash_and_realized_pnl(self, raw_quote_for_company_mock):
        raw_quote_for_company_mock.side_effect = [
            {"current_price": 10.0, "source_currency": "USD"},
            {"current_price": 12.0, "source_currency": "USD"},
        ]
        execute_buy(self.user, self.company, amount="100")
        execute_sell(self.user, self.company, quantity="5")

        portfolio = PaperPortfolio.objects.get(user=self.user)
        position = PaperPosition.objects.get(portfolio=portfolio, company=self.company)

        self.assertEqual(portfolio.available_cash, Decimal("99960.00"))
        self.assertEqual(position.quantity, Decimal("5.000000"))
        self.assertEqual(position.realized_pnl, Decimal("10.00"))

    @patch("users.portfolio.converted_quote_for_company")
    @patch("users.portfolio.raw_quote_for_company")
    def test_holdings_valuation_and_total_equity(self, raw_quote_for_company_mock, converted_quote_for_company_mock):
        raw_quote_for_company_mock.return_value = {"current_price": 10.0, "source_currency": "USD"}
        execute_buy(self.user, self.company, amount="100")

        converted_quote_for_company_mock.return_value = {
            "current_price": 15.0,
            "source_currency": "USD",
            "previous_close": 14.0,
            "change_price": 1.0,
            "change_percent": 7.14,
        }
        summary = build_portfolio_summary(self.user)

        self.assertEqual(summary["holdings_value"], "150.00")
        self.assertEqual(summary["available_cash"], "99900.00")
        self.assertEqual(summary["total_equity"], "100050.00")
        self.assertEqual(summary["total_return"], "50.00")

    def test_transaction_history_orders_descending_and_stable(self):
        portfolio = get_or_create_portfolio(self.user)
        now = timezone.now()

        tx_one = PaperTransaction.objects.create(
            portfolio=portfolio,
            company=self.company,
            transaction_type=PaperTransaction.TYPE_BUY,
            quantity=Decimal("1.0"),
            price_per_share=Decimal("10.0"),
            total_amount=Decimal("10.00"),
            cash_delta=Decimal("-10.00"),
            portfolio_currency="USD",
            source_currency="USD",
            executed_at=now,
        )
        tx_two = PaperTransaction.objects.create(
            portfolio=portfolio,
            company=self.company,
            transaction_type=PaperTransaction.TYPE_SELL,
            quantity=Decimal("1.0"),
            price_per_share=Decimal("11.0"),
            total_amount=Decimal("11.00"),
            cash_delta=Decimal("11.00"),
            portfolio_currency="USD",
            source_currency="USD",
            executed_at=now,
        )
        PaperTransaction.objects.create(
            portfolio=portfolio,
            company=self.company,
            transaction_type=PaperTransaction.TYPE_DEPOSIT,
            total_amount=Decimal("100.00"),
            cash_delta=Decimal("100.00"),
            portfolio_currency="USD",
            source_currency="USD",
            executed_at=now - timedelta(days=1),
        )

        page = fetch_transaction_page(self.user, limit=10)
        ordered_ids = [item["id"] for item in page["items"]]

        self.assertEqual(ordered_ids[0], max(tx_one.id, tx_two.id))
        self.assertEqual(ordered_ids[1], min(tx_one.id, tx_two.id))
        self.assertGreater(len(ordered_ids), 2)

    @patch("users.portfolio.raw_quote_for_company")
    def test_chart_marker_payload_contains_only_buys_and_sells(self, raw_quote_for_company_mock):
        raw_quote_for_company_mock.side_effect = [
            {"current_price": 10.0, "source_currency": "USD"},
            {"current_price": 12.0, "source_currency": "USD"},
        ]
        execute_buy(self.user, self.company, amount="100")
        execute_sell(self.user, self.company, quantity="5")

        portfolio = get_or_create_portfolio(self.user)
        PaperTransaction.objects.create(
            portfolio=portfolio,
            transaction_type=PaperTransaction.TYPE_DEPOSIT,
            total_amount=Decimal("50.00"),
            cash_delta=Decimal("50.00"),
            portfolio_currency="USD",
            source_currency="USD",
            executed_at=timezone.now(),
        )

        markers = build_chart_markers(self.user, self.company)
        marker_types = [item["transaction_type"] for item in markers]

        self.assertEqual(marker_types, [PaperTransaction.TYPE_BUY, PaperTransaction.TYPE_SELL])
