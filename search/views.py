# StockP\stockapp\search\views.py

from django.shortcuts import render, get_object_or_404
from django.db.models import Q
from django.http import JsonResponse
from django.template.loader import render_to_string
from .models import Company
from urllib.parse import unquote


def company_search_results(query, limit=10):
    normalized_query = (query or "").strip().lower()
    results = Company.objects.exclude(ticker__exact="")

    if normalized_query:
        results = results.filter(
            Q(ticker__icontains=normalized_query) | Q(name__icontains=normalized_query)
        )
        results_list = list(results)
        results_list.sort(key=lambda company: (
            0 if company.ticker.lower().startswith(normalized_query) else 1,
            len(company.ticker),
            company.ticker.lower(),
        ))
        return normalized_query, results_list[:limit]

    return normalized_query, list(results.order_by("ticker")[:limit])


def search_view(request):
    """
    Handle search requests for companies based on a query string.
    Returns a list of companies filtered by ticker or name, sorted by relevance to the query,
    then by ticker length and ticker. Supports both full page rendering and AJAX responses.
    """
    # Get the query parameter from the GET request, default to empty string if not provided
    query, results = company_search_results(request.GET.get('q', ''), limit=10)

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


def watchlist_suggestions(request):
    query, results = company_search_results(request.GET.get("q", ""), limit=8)
    results_html = render_to_string(
        "search/watchlist_suggestions_partial.html",
        {"query": query, "results": results},
        request=request,
    )
    return JsonResponse({"results_html": results_html})


def company_detail(request, ticker):
    """
    Display details for a specific company based on its ticker.
    """
    # Decode the ticker from the URL and retrieve the corresponding company
    decoded_ticker = unquote(ticker)
    company = get_object_or_404(Company, ticker__iexact=decoded_ticker)
    
    # Render the company detail template with the company object
    return render(request, 'search/company_detail.html', {'company': company})
