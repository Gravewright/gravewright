from django.urls import path
from . import views, media
from gravewright.dice.views import tray_preferences
from gravewright.tokens.views import death_marker_preference
from .permission_views import document_permissions
from .presentations import asset as presentation_asset, read as presentation_read
from gravewright.chat.card_attachments import media as chat_card_media

app_name = 'table'
urlpatterns = [path('game/<uuid:campaign_id>/chat', views.table, {'detached_chat': True}, name='chat-window'), path('game/<uuid:campaign_id>', views.table, name='workspace')]

urlpatterns += [
    path('api/containers/<uuid:campaign_id>/document-presentation/<str:ticket>', presentation_read),
    path('game/document-presentation/<str:ticket>/asset/<uuid:asset_id>', presentation_asset),
    path('api/containers/<uuid:campaign_id>/dice-preferences', tray_preferences),
    path('api/containers/<uuid:campaign_id>/death-marker', death_marker_preference),
    path('api/containers/<uuid:campaign_id>/ownership/<str:kind>/<str:resource_id>', document_permissions),
    path("game/chat/<int:message_id>/cards/<int:attachment_id>/<str:face>", chat_card_media),
    path('api/containers/<uuid:campaign_id>/permissions-members', views.permission_members),
    path('api/containers/<uuid:campaign_id>/modules-native/<str:module>', views.module_state),
    path('api/containers/<uuid:campaign_id>/mindmaps-read/<str:method>', views.mindmap_read),
    path('api/containers/<uuid:campaign_id>/media/<str:kind>', media.upload),
    path('game/audio/<uuid:track_id>', media.audio_file),
    path('game/cards/<str:kind>/<uuid:object_id>/<str:face>', media.card_file),
]
