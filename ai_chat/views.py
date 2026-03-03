# StockP\stockapp\ai_chat\views.py

from django.shortcuts import render

def chat(request):
    return render(request, 'ai_chat/chat.html')
