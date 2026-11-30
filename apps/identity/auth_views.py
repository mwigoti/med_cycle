from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView, TokenRefreshView

from common.throttles import AuthenticationRateThrottle


class ThrottledTokenObtainPairView(TokenObtainPairView):
    throttle_classes = (AuthenticationRateThrottle,)


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = (AuthenticationRateThrottle,)


class ThrottledTokenBlacklistView(TokenBlacklistView):
    throttle_classes = (AuthenticationRateThrottle,)
