# StockP\stockapp\search\urls.py

from django.urls import path
from .views import search_view, company_detail

urlpatterns = [
    path('', search_view, name='search_view'), 
    path('company/<path:ticker>/', company_detail, name='company_detail'),
]