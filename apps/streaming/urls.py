from django.urls import path

from . import views

app_name = "streaming"

urlpatterns = [
    path("watch/video/<uuid:file_uuid>/", views.watch_video, name="watch_video"),
    path("watch/pdf/<uuid:file_uuid>/", views.watch_pdf, name="watch_pdf"),
    path("stream/pdf/<uuid:file_uuid>/", views.pdf_data, name="pdf_data"),
    path(
        "stream/hls/<uuid:file_uuid>/playlist.m3u8",
        views.hls_playlist,
        name="hls_playlist",
    ),
    path("stream/hls/<uuid:file_uuid>/key", views.hls_key, name="hls_key"),
    path(
        "stream/hls/<uuid:file_uuid>/segment/<str:segment_name>",
        views.hls_segment,
        name="hls_segment",
    ),
    path("stream/video/<uuid:file_uuid>/raw/", views.raw_video, name="raw_video"),
    path(
        "stream/session/<uuid:session_id>/end/",
        views.session_end,
        name="session_end",
    ),
]
