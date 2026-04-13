# StockP\stockapp\search\urls.py

from django.urls import path
from .views import company_detail, search_view, watchlist_suggestions

urlpatterns = [
    path('', search_view, name='search_view'), 
    path('watchlist-suggestions/', watchlist_suggestions, name='watchlist_suggestions'),
    path('company/<path:ticker>/', company_detail, name='company_detail'),
]
