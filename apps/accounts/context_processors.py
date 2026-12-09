from django.conf import settings


def site_context(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "ASSET_VERSION": settings.ASSET_VERSION,
        "DEBUG_MODE": settings.DEBUG,
    }
