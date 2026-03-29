# StockP\stockapp\stocks\urls.py

from django.urls import path
from . import views

app_name = 'stocks'  
urlpatterns = [
    path('<path:ticker>/', views.stock_detail, name='stock_detail'),
]
