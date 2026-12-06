from django.urls import path

from . import chat, views

urlpatterns = [
    path('mcp', views.endpoint),
    path('api/tables/<uuid:campaign_id>/assistant', chat.endpoint),
]
