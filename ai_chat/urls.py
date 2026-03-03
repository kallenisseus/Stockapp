# StockP\stockapp\ai_chat\urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('', views.chat, name='chat'),
    # Add more paths as needed
]