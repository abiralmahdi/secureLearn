from django.urls import path

from . import views

app_name = "sharing"

urlpatterns = [
    path("search/", views.student_search, name="student_search"),
    path("<int:content_id>/share/", views.share, name="share"),
    path("<int:content_id>/revoke/", views.revoke, name="revoke"),
]
