from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from .serializers import ApiRootSerializer, CurrentUserSerializer


@extend_schema(responses=ApiRootSerializer)
@api_view(["GET"])
@permission_classes([AllowAny])
def api_root(request):
    """Small versioned discovery response; no domain data is exposed here."""
    return Response({"service": "MedCycle API", "version": request.version})


@extend_schema(responses=CurrentUserSerializer)
@api_view(["GET"])
def current_user(request):
    """Return the authenticated identity without organization/domain data."""
    user = request.user
    return Response(
        {
            "id": str(user.pk),
            "username": user.get_username(),
            "email": user.email,
            "isStaff": user.is_staff,
        }
    )
