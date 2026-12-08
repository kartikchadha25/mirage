from ..config import Settings
from .base import NotInPlan, ZoomInfoClient, ZoomInfoError


def make_client(settings: Settings) -> ZoomInfoClient:
    if settings.mode == "live":
        from .rest import RestClient
        return RestClient(settings.zoominfo_client_id, settings.zoominfo_client_secret,
                          settings.zoominfo_token_url, settings.zoominfo_api_base)
    from .standin import StandInClient
    return StandInClient(gated_tools=settings.standin_gated_tools)


__all__ = ["make_client", "NotInPlan", "ZoomInfoClient", "ZoomInfoError"]
