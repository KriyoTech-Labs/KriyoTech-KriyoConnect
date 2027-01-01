from django.http import JsonResponse
from django.db import DatabaseError


class PlatformMaintenanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (request.method not in {'GET', 'HEAD', 'OPTIONS'} and request.path.startswith('/api/v1/')
                and not request.path.startswith(('/api/v1/platform/', '/api/v1/admin/', '/api/v1/auth/',
                                                 '/api/v1/billing/', '/api/v1/support/', '/api/v1/support-access/'))):
            from .platform_settings import setting_value
            try:
                maintenance = setting_value('maintenance_mode')
            except DatabaseError:
                return JsonResponse({'detail': 'Platform configuration is temporarily unavailable.'}, status=503)
            if maintenance:
                return JsonResponse({'detail': 'The platform is temporarily in read-only maintenance mode.'}, status=503)
        return self.get_response(request)
