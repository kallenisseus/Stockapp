from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from search.models import Company
from stockapp.currency import SUPPORTED_CURRENCIES


LANGUAGE_CHOICES = [
    ("en", "English"),
    ("sv", "Svenska"),
]


CURRENCY_CHOICES = [(currency, currency) for currency in SUPPORTED_CURRENCIES]
MONEY_MAX_DIGITS = 18
QUANTITY_MAX_DIGITS = 20


class UserPreference(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="preferences",
    )
    language = models.CharField(max_length=8, choices=LANGUAGE_CHOICES, default="en")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="USD")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} preferences"


class UserWatchlist(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="watchlist_items",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="watchlisted_by",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "company")
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.user.username}: {self.company.ticker}"


class PaperPortfolio(models.Model):
    DEFAULT_STARTING_BUDGET = Decimal("100000.00")

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="paper_portfolio",
    )
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="USD")
    total_budget = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=2,
        default=DEFAULT_STARTING_BUDGET,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    available_cash = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=2,
        default=DEFAULT_STARTING_BUDGET,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("user_id",)

    def __str__(self):
        return f"{self.user.username} paper portfolio ({self.currency})"


class PaperPosition(models.Model):
    portfolio = models.ForeignKey(
        PaperPortfolio,
        on_delete=models.CASCADE,
        related_name="positions",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="paper_positions",
    )
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    average_cost = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=4,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    realized_pnl = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("company__ticker",)
        constraints = [
            models.UniqueConstraint(
                fields=("portfolio", "company"),
                name="unique_paper_position_per_portfolio_company",
            ),
        ]
        indexes = [
            models.Index(fields=("portfolio", "company")),
        ]

    def __str__(self):
        return f"{self.portfolio.user.username} {self.company.ticker} ({self.quantity})"


class PaperTransaction(models.Model):
    TYPE_BUY = "BUY"
    TYPE_SELL = "SELL"
    TYPE_DEPOSIT = "DEPOSIT"
    TYPE_RESET = "RESET"
    TYPE_CHOICES = (
        (TYPE_BUY, "Buy"),
        (TYPE_SELL, "Sell"),
        (TYPE_DEPOSIT, "Deposit"),
        (TYPE_RESET, "Reset"),
    )

    portfolio = models.ForeignKey(
        PaperPortfolio,
        on_delete=models.CASCADE,
        related_name="transactions",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="paper_transactions",
    )
    transaction_type = models.CharField(max_length=12, choices=TYPE_CHOICES)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=6,
        null=True,
        blank=True,
    )
    price_per_share = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=4,
        null=True,
        blank=True,
    )
    total_amount = models.DecimalField(
        max_digits=MONEY_MAX_DIGITS,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    cash_delta = models.DecimalField(max_digits=MONEY_MAX_DIGITS, decimal_places=2)
    portfolio_currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="USD")
    source_currency = models.CharField(max_length=8, blank=True)
    reference_price_source = models.CharField(max_length=40, blank=True)
    notes = models.CharField(max_length=240, blank=True)
    executed_at = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-executed_at", "-id")
        indexes = [
            models.Index(fields=("portfolio", "executed_at", "id")),
            models.Index(fields=("portfolio", "company", "executed_at", "id")),
            models.Index(fields=("portfolio", "transaction_type", "executed_at", "id")),
        ]

    def __str__(self):
        symbol = self.company.ticker if self.company_id else "-"
        return f"{self.portfolio.user.username} {self.transaction_type} {symbol}"
