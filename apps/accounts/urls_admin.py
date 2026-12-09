from django.urls import path

from . import views

app_name = "accounts_admin"

urlpatterns = [
    path("", views.student_list, name="student_list"),
    path("<int:pk>/", views.student_detail, name="student_detail"),
    path("<int:pk>/edit/", views.student_edit, name="student_edit"),
    path("<int:pk>/toggle/", views.student_toggle_active, name="student_toggle"),
]
