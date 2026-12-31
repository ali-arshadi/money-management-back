from django.urls import path
from ledger import views

urlpatterns = [
    path("api/session/", views.session),
    path("api/nodes/", views.nodes),
    path("api/entries/<int:pk>/", views.entry),
    path("api/entries/", views.entries),
]
