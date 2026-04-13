# StockP\stockapp\stockapp\urls.py

from django.contrib import admin
from django.urls import path, include
from users.views import StockAppLoginView


urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('home.urls')),       
    path('ai_chat/', include('ai_chat.urls')),
    path('search/', include('search.urls')),
    path('stocks/', include('stocks.urls')),
    path('users/', include('users.urls')),
    path('accounts/login/', StockAppLoginView.as_view(), name='account_login'),
    path('accounts/', include('allauth.urls')),
    path("news/", include("news.urls")),
]
