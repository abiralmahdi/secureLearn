from django.urls import path

from . import views_student

app_name = "student"

urlpatterns = [
    path("", views_student.dashboard, name="dashboard"),
    path("materials/", views_student.materials, name="materials"),
    path("content/<int:pk>/", views_student.content_detail, name="content_detail"),
]
