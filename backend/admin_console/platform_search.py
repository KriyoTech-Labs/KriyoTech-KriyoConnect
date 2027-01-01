from urllib.parse import urlencode
from django.db.models import Q
from rest_framework import serializers
from rest_framework.response import Response
from accounts.models import User
from tenants.models import Tenant
from .models import Feature, PlatformSupportTicket
from .platform_access import capabilities_for
from .platform_views import PlatformView


class Search(PlatformView):
    capabilities = {'GET': 'overview.read'}

    def get(self, request):
        query = serializers.CharField(min_length=2, max_length=100).run_validation(request.query_params.get('q'))
        capabilities = capabilities_for(request.admin_staff)
        results = []
        if 'organizations.read' in capabilities:
            for row in Tenant.objects.filter(is_deleted=False).filter(Q(name__icontains=query) | Q(workspace_key__icontains=query)).order_by('name', 'pk')[:5]:
                results.append({'type': 'Organization', 'label': row.name, 'href': '/admin-console/tools/organization?' + urlencode({'organization': row.pk})})
        if 'users.read' in capabilities:
            for row in User.objects.filter(email__icontains=query).order_by('email', 'pk')[:5]:
                results.append({'type': 'User', 'label': row.email, 'href': '/admin-console/tools/users?' + urlencode({'q': row.email})})
        if 'applications.read' in capabilities:
            for row in Feature.objects.filter(Q(name__icontains=query) | Q(key__icontains=query)).order_by('name', 'pk')[:5]:
                results.append({'type': 'Application', 'label': row.name, 'href': '/admin-console/tools/applications?' + urlencode({'q': row.key})})
        if 'support.read' in capabilities:
            for row in PlatformSupportTicket.objects.filter(tenant__is_deleted=False, subject__icontains=query).order_by('-created_at', '-pk')[:5]:
                results.append({'type': 'Support ticket', 'label': row.subject, 'href': '/admin-console/tools/tickets?' + urlencode({'q': row.subject})})
        return Response({'results': results})
