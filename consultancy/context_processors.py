from django.db.utils import OperationalError, ProgrammingError

from .models import SiteSetting


def site_settings(request):
    """Expose editable SiteSetting fields globally across templates."""
    try:
        settings_obj = SiteSetting.objects.order_by("pk").first() or SiteSetting()
    except (OperationalError, ProgrammingError):
        settings_obj = SiteSetting()
    return {"site_settings": settings_obj}
