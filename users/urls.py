# StockP\stockapp\users\urls.py

from django.urls import path
from . import views

app_name = 'users'

urlpatterns = [
    path('currency/', views.update_currency, name='update_currency'),
    path('profile/', views.users_view, name='profile'),
]
