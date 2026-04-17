# StockP\stockapp\ai_chat\urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('', views.chat, name='chat'),
    path("home/ask/", views.ask_home_ai, name="ask_home_ai"),
    path("home/prediction/", views.ask_home_prediction, name="ask_home_prediction"),
    path("stock/<path:ticker>/ask/", views.ask_stock_ai, name="ask_stock_ai"),
]
