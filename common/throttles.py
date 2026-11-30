from rest_framework.throttling import ScopedRateThrottle


class AuthenticationRateThrottle(ScopedRateThrottle):
    scope = "auth"


class SensitiveRateThrottle(ScopedRateThrottle):
    scope = "sensitive"
