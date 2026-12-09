from django.urls import path

from . import views

app_name = "secure_links_admin"

urlpatterns = [
    path("", views.link_list, name="list"),
    path("new/", views.link_create, name="create"),
    path("<int:pk>/", views.link_detail, name="detail"),
    path("<int:pk>/revoke/", views.link_revoke, name="revoke"),
    path("<int:pk>/reactivate/", views.link_reactivate, name="reactivate"),
    path("<int:pk>/users/add/", views.link_add_users, name="add_users"),
]
