# StockP\stockapp\home\urls.py 

from django.urls import path, include
from . import views

urlpatterns = [
    path('', views.home_view, name='home'),
    # Add more paths as needed
]
