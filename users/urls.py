# StockP\stockapp\users\urls.py

from django.urls import path
from . import views

urlpatterns = [
    path('profile/', views.users_view, name='profile'),
]