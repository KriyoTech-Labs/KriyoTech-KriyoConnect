from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from ipaddress import ip_address, ip_network
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from .models import PlatformSetting
from .platform_services import record
from .platform_views import PlatformView

DEFAULTS = {'registration_enabled': True, 'maintenance_mode': False, 'default_currency': 'INR',
            'default_timezone': 'Asia/Kolkata', 'terms_url': '', 'privacy_url': '',
            'platform_mfa_max_age_minutes': 1440, 'platform_ip_allowlist': []}


def setting_value(key):
    row = PlatformSetting.objects.filter(pk=key).first()
    return row.value if row else DEFAULTS[key]


def platform_source_allowed(request):
    values = setting_value('platform_ip_allowlist')
    if not isinstance(values, list):
        return False
    if not values:
        return True
    try:
        source = ip_address(request.META.get('REMOTE_ADDR', '')) if request else None
        return source is not None and all(isinstance(value, str) for value in values) and any(source in ip_network(value, strict=False) for value in values)
    except (ValueError, TypeError):
        return False


class SettingChange(serializers.Serializer):
    key = serializers.ChoiceField(choices=list(DEFAULTS))
    value = serializers.JSONField()
    reason = serializers.CharField(min_length=8, max_length=500)

    def validate(self, data):
        key, value = data['key'], data['value']
        if key in {'maintenance_mode', 'registration_enabled'} and type(value) is not bool:
            raise serializers.ValidationError('This setting requires a boolean value.')
        if key == 'default_currency':
            data['value'] = serializers.RegexField(r'^[A-Z]{3}$').run_validation(value)
        if key == 'default_timezone':
            if not isinstance(value, str):
                raise serializers.ValidationError('Timezone must be a string.')
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError):
                raise serializers.ValidationError('Choose an IANA timezone.') from None
        if key == 'platform_mfa_max_age_minutes':
            if type(value) is not int or not 5 <= value <= 1440:
                raise serializers.ValidationError('Platform MFA assurance must be an integer from 5 to 1440 minutes.')
        if key == 'platform_ip_allowlist':
            if not isinstance(value, list) or len(value) > 100 or any(not isinstance(item, str) for item in value):
                raise serializers.ValidationError('Use a list of at most 100 IP addresses or CIDR ranges.')
            try:
                networks = [ip_network(item, strict=False) for item in value]
                if networks and not any(ip_address(self.context['request'].META.get('REMOTE_ADDR', '')) in network for network in networks):
                    raise serializers.ValidationError('Keep the current observed connection address in the allowlist to avoid locking yourself out.')
            except ValueError:
                raise serializers.ValidationError('Use valid IP addresses and CIDR ranges.') from None
            data['value'] = [str(network) for network in networks]
        if key in {'terms_url', 'privacy_url'} and value != '':
            data['value'] = serializers.URLField(max_length=500).run_validation(value)
            if not data['value'].startswith('https://'):
                raise serializers.ValidationError('Legal document links must use HTTPS.')
        return data


class Settings(PlatformView):
    capabilities = {'GET': 'settings.read', 'PATCH': 'settings.manage'}

    def get(self, request):
        overrides = dict(PlatformSetting.objects.values_list('key', 'value'))
        response = Response({key: overrides.get(key, value) for key, value in DEFAULTS.items()})
        try:
            response['X-Observed-Connection-IP'] = str(ip_address(request.META.get('REMOTE_ADDR', '')))
        except ValueError:
            pass
        return response

    @extend_schema(request=SettingChange)
    @transaction.atomic
    def patch(self, request):
        form = SettingChange(data=request.data, context={'request': request})
        form.is_valid(raise_exception=True)
        data = form.validated_data
        previous = setting_value(data['key'])
        setting, _ = PlatformSetting.objects.update_or_create(key=data['key'], defaults={'value': data['value']})
        record(request, 'PLATFORM_SETTING_CHANGED', setting, reason=data['reason'], metadata={'key': setting.pk, 'before': previous, 'after': setting.value})
        return Response({'key': setting.pk, 'value': setting.value})
