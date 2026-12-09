from django.urls import path

from . import views

app_name = "secure_links_public"

urlpatterns = [
    path("s/<str:token>/", views.resolve, name="resolve"),
]
