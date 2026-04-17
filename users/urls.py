# StockP\stockapp\users\urls.py

from django.urls import path
from . import views
from . import portfolio_views

app_name = 'users'

urlpatterns = [
    path('currency/', views.update_currency, name='update_currency'),
    path('profile/', views.users_view, name='profile'),
    path("portfolio/summary/", portfolio_views.portfolio_summary_api, name="portfolio_summary_api"),
    path("portfolio/holdings/", portfolio_views.portfolio_holdings_api, name="portfolio_holdings_api"),
    path("portfolio/transactions/", portfolio_views.portfolio_transactions_api, name="portfolio_transactions_api"),
    path("portfolio/budget/", portfolio_views.portfolio_budget_api, name="portfolio_budget_api"),
    path("portfolio/trade/<path:ticker>/", portfolio_views.portfolio_trade_api, name="portfolio_trade_api"),
]
