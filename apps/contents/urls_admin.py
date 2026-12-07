from django.urls import path

from . import views_admin

app_name = "contents_admin"

urlpatterns = [
    path("", views_admin.content_list, name="list"),
    path("add/", views_admin.content_create, name="create"),
    path("<int:pk>/", views_admin.content_detail, name="detail"),
    path("<int:pk>/edit/", views_admin.content_edit, name="edit"),
    path("<int:pk>/archive/", views_admin.content_archive, name="archive"),
    path("<int:pk>/delete/", views_admin.content_delete, name="delete"),
    path("<int:pk>/files/upload/", views_admin.file_upload, name="file_upload"),
    path("<int:pk>/files/<uuid:file_uuid>/delete/", views_admin.file_delete, name="file_delete"),
    path("<int:pk>/files/<uuid:file_uuid>/replace/", views_admin.file_replace, name="file_replace"),
    path("<int:pk>/files/<uuid:file_uuid>/move/", views_admin.file_move, name="file_move"),
    path("thumbnail/<int:pk>/", views_admin.content_thumbnail, name="thumbnail"),
]
