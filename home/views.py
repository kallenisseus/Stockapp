# StockP\stockapp\home\views.py

from django.shortcuts import render

def home_view(request):

    stocks = [
    {"symbol": "AAPL", "name": "Apple Inc.", "price": 195.12, "change": "+1.23%"},
    {"symbol": "MSFT", "name": "Microsoft Corp.", "price": 410.55, "change": "-0.45%"},
    {"symbol": "TSLA", "name": "Tesla Inc.", "price": 245.67, "change": "+2.10%"},
    {"symbol": "NVDA", "name": "NVIDIA Corp.", "price": 890.34, "change": "+0.98%"},
    {"symbol": "TSLA", "name": "Tesla Inc.", "price": 245.67, "change": "+2.10%"},
    {"symbol": "NVDA", "name": "NVIDIA Corp.", "price": 890.34, "change": "+0.98%"},
    # ...more stocks...
]
    return render(request, "home/home.html", {"stocks": stocks})

    