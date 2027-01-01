"""Read-only queries against the existing Prometheus deployment."""
import json
import math
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from django.conf import settings
from django_prometheus.conf import NAMESPACE
from rest_framework.response import Response
from .platform_views import PlatformView


class NoMonitoringRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('Monitoring redirects are not supported.')


def query_prometheus(expression):
    base = getattr(settings, 'PLATFORM_PROMETHEUS_URL', '').rstrip('/')
    token = getattr(settings, 'PLATFORM_PROMETHEUS_TOKEN', '')
    parsed = urlsplit(base)
    if parsed.scheme not in {'https', 'http'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or token and parsed.scheme != 'https':
        raise ValueError('Invalid monitoring source configuration.')
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    request = Request(base+'/api/v1/query?'+urlencode({'query': expression}), headers=headers)
    with build_opener(NoMonitoringRedirect()).open(request, timeout=4) as response:
        body = response.read(65537)
        if len(body) > 65536:
            raise ValueError('Monitoring response exceeded the supported size.')
        data = json.loads(body)
        if data.get('status') != 'success':
            raise ValueError('Monitoring query was not successful.')
        return data['data']['result']


class Monitoring(PlatformView):
    capabilities = {'GET': 'overview.read'}

    def get(self, request):
        if not getattr(settings, 'PLATFORM_PROMETHEUS_URL', ''):
            return Response({'status': 'NOT_CONFIGURED', 'source': 'Prometheus', 'metrics': {}, 'module_requests': []})
        prefix = f'{NAMESPACE}_' if NAMESPACE else ''
        responses = prefix+'django_http_responses_total_by_status_total'
        latency = prefix+'django_http_requests_latency_including_middlewares_seconds'
        expressions = {
            'backend_http_requests_24h': f'sum(increase({prefix}django_http_requests_before_middlewares_total[24h]))',
            'server_error_percentage_24h': f'((sum(increase({responses}{{status=~"5.."}}[24h])) or vector(0)) / sum(increase({responses}[24h]))) * 100',
            'mean_backend_latency_ms_5m': f'sum(rate({latency}_sum[5m])) / sum(rate({latency}_count[5m])) * 1000',
            'module_requests': f'topk(10, sum by(module)(increase({prefix}kriyoconnect_module_requests_total[24h])))',
        }
        try:
            with ThreadPoolExecutor(max_workers=4) as executor:
                observations = dict(zip(expressions, executor.map(query_prometheus, expressions.values())))
            metrics = {}
            for key in expressions:
                if key == 'module_requests':
                    continue
                value = float(observations[key][0]['value'][1]) if observations[key] else None
                metrics[key] = value if value is not None and math.isfinite(value) else None
            modules = []
            for row in observations['module_requests'][:10]:
                value = float(row['value'][1])
                if math.isfinite(value):
                    modules.append({'module': row['metric'].get('module', ''), 'requests_24h': value})
        except (HTTPError, URLError, OSError, ValueError, KeyError, TypeError, IndexError):
            return Response({'status': 'UNAVAILABLE', 'source': 'Prometheus', 'metrics': {}, 'module_requests': []}, status=503)
        return Response({'status': 'OBSERVED', 'source': 'Prometheus', 'metrics': metrics, 'module_requests': modules})
