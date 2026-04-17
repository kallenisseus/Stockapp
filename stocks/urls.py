# StockP\stockapp\stocks\urls.py

from django.urls import path
from . import views

app_name = 'stocks'  
urlpatterns = [
    path('<path:ticker>/payload/', views.stock_detail_payload, name='stock_detail_payload'),
    path('<path:ticker>/payload/background/', views.stock_detail_background_payload, name='stock_detail_background_payload'),
    path('<path:ticker>/intelligence/<str:category>/', views.stock_detail_intelligence_page, name='stock_detail_intelligence_page'),
    path('<path:ticker>/paper/', views.stock_detail_paper_payload, name='stock_detail_paper_payload'),
    path('<path:ticker>/paper/trade/', views.stock_detail_paper_trade, name='stock_detail_paper_trade'),
    path('<path:ticker>/', views.stock_detail, name='stock_detail'),
]
