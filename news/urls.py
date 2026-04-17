from django.urls import path
from . import views

urlpatterns = [
    path("", views.news_page, name="news_page"),
    path("global/page/", views.global_intelligence_page, name="global_intelligence_page"),
]
