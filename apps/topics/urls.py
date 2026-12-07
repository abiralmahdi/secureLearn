from django.urls import path

from . import views

app_name = "topics"

urlpatterns = [
    path("", views.topic_list, name="list"),
    path("add/", views.topic_create, name="create"),
    path("<int:pk>/edit/", views.topic_edit, name="edit"),
    path("<int:pk>/delete/", views.topic_delete, name="delete"),
    path("thumbnail/<int:pk>/", views.topic_thumbnail, name="thumbnail"),
]
