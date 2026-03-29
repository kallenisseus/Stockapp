# StockP\stockapp\search\views.py

from django.shortcuts import render, get_object_or_404
from django.db.models import Q, F
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.db.models.functions import Length
from .models import Company
from urllib.parse import unquote

def search_view(request):
    """
    Handle search requests for companies based on a query string.
    Returns a list of companies filtered by ticker or name, sorted by relevance to the query,
    then by ticker length and ticker. Supports both full page rendering and AJAX responses.
    """
    # Get the query parameter from the GET request, default to empty string if not provided
    query = request.GET.get('q', '').strip().lower()

    # Retrieve all companies, excluding those with empty tickers
    results = Company.objects.exclude(ticker__exact='')

    if query:
        # Filter companies where either ticker or name contains the query (case-insensitive)
        results = results.filter(
            Q(ticker__icontains=query) | Q(name__icontains=query)
        )
        
        # Convert queryset to list and sort with custom relevance logic
        results_list = list(results)
        results_list.sort(key=lambda x: (
            0 if x.ticker.lower().startswith(query) else 1,  # 0 for prefix, 1 for substring
            len(x.ticker),  # Sort by ticker length
            x.ticker.lower()  # Sort alphabetically
        ))
        results = results_list[:10]
    else:
        # If no query, sort companies by ticker alphabetically
        results = results.order_by('ticker')[:10]

    # Prepare context dictionary with query and results
    context = {
        'query': query,
        'results': results,
    }

    # Check if the request is an AJAX call
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        # Render the partial template and return JSON response for AJAX
        results_html = render_to_string('search/search_results_partial.html', context)
        return JsonResponse({'results_html': results_html})

    # Render the full search results page for non-AJAX requests
    return render(request, 'search/search_results.html', context)

def company_detail(request, ticker):
    """
    Display details for a specific company based on its ticker.
    """
    # Decode the ticker from the URL and retrieve the corresponding company
    decoded_ticker = unquote(ticker)
    company = get_object_or_404(Company, ticker__iexact=decoded_ticker)
    
    # Render the company detail template with the company object
    return render(request, 'search/company_detail.html', {'company': company})
