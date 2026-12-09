from django.urls import path

from . import views

app_name = "secure_links"

urlpatterns = [
    path("", views.student_link_list, name="list"),
]
