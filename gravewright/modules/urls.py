from django.urls import path

from . import cards, database, domain_files, events, frontend, live, operations, presentations, private_files, views, workflows

urlpatterns = [
    path("api/tables/<uuid:table_id>/api", frontend.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/api", frontend.call),
    path("api/tables/<uuid:table_id>/files", domain_files.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/files", domain_files.call),
    path("api/marketplace/status", views.marketplace_status),
    path("api/marketplace/default", views.default_marketplace),
    path("api/marketplace", views.marketplace),
    path("api/marketplace/install", views.install),
    path("api/module-packages/install-local", views.local_install),
    path("api/module-packages", views.installed),
    path("api/module-packages/update", views.update_package),
    path("api/module-packages/remove", views.remove_package),
    path("api/module-packages/removal-preview", views.removal_preview),
    path(
        "api/module-packages/<str:module_id>/<str:version>/<str:digest>/<path:asset>",
        views.asset,
    ),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/card", cards.call),
    path("api/tables/<uuid:table_id>/card-images/<int:message_id>", cards.image),
    path("api/tables/<uuid:table_id>/live-images/<uuid:entry_id>/<uuid:image_id>", live.image),
    path("api/tables/<uuid:table_id>/modules", views.state),
    path("api/tables/<uuid:table_id>/modules/system", views.table_system),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/storage", views.storage),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/live", live.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/presentations", presentations.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/database", database.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/events", events.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/operations", operations.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/workflows", workflows.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/private", private_files.call),
    path("api/tables/<uuid:table_id>/modules/<str:module_id>/private/<path:name>", private_files.call),
]
