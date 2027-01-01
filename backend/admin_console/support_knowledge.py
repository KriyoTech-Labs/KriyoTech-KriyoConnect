"""Operator-authored help articles; no import of private tenant AI knowledge."""
from django.db import transaction
from django.db.models import Avg, Count, F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.browser_sessions import NoStoreAuth
from accounts.models import Membership
from .models import PlatformSupportArticle, PlatformSupportTicket
from .platform_services import record
from .platform_views import PlatformView, page_response
from .support_center import redact


def article_data(row):
    return {'id': str(row.pk), 'title': row.title, 'category': row.category, 'body': row.body,
            'published': row.published, 'updated_at': row.updated_at}


def article_rows(request, published_only=False):
    rows = PlatformSupportArticle.objects.order_by('title', 'pk')
    if published_only:
        rows = rows.filter(published=True)
    query = request.query_params.get('q', '')[:200]
    if query:
        rows = rows.filter(Q(title__icontains=query) | Q(category__icontains=query) | Q(body__icontains=query))
    return rows


class ArticleInput(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    category = serializers.SlugField(max_length=60)
    body = serializers.CharField(max_length=20000)
    published = serializers.BooleanField()
    reason = serializers.CharField(min_length=8, max_length=500)


class SupportArticles(PlatformView):
    capabilities = {'GET': 'support.read', 'POST': 'support.manage', 'PUT': 'support.manage'}

    def get(self, request, article_id=None):
        if article_id:
            return Response(article_data(get_object_or_404(article_rows(request), pk=article_id)))
        return page_response(request, article_rows(request), article_data)

    @extend_schema(request=ArticleInput)
    @transaction.atomic
    def post(self, request, article_id=None):
        if article_id:
            from rest_framework.exceptions import MethodNotAllowed
            raise MethodNotAllowed('POST')
        return self.write(request)

    @extend_schema(request=ArticleInput)
    @transaction.atomic
    def put(self, request, article_id=None):
        if article_id is None:
            from rest_framework.exceptions import MethodNotAllowed
            raise MethodNotAllowed('PUT')
        return self.write(request, get_object_or_404(PlatformSupportArticle.objects.select_for_update(), pk=article_id))

    def write(self, request, article=None):
        form = ArticleInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = dict(form.validated_data)
        reason = values.pop('reason')
        created = article is None
        article = article or PlatformSupportArticle()
        before = article.published
        for key, value in values.items():
            setattr(article, key, redact(value) if key in {'title', 'body'} else value)
        article.updated_by = request.user
        article.save()
        record(request, 'SUPPORT_ARTICLE_SAVED', article, reason=reason, metadata={'before_published': before, 'published': article.published})
        return Response(article_data(article), status=201 if created else 200)


class CustomerArticles(NoStoreAuth, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        get_object_or_404(Membership, user=request.user, is_active=True, tenant__is_deleted=False,
            tenant__workspace_key=request.headers.get('X-Workspace', ''), branch_scope_enabled=False)
        return page_response(request, article_rows(request, True), article_data)


class SupportAnalytics(PlatformView):
    capabilities = {'GET': 'support.read'}

    def get(self, request):
        rows = PlatformSupportTicket.objects.filter(tenant__is_deleted=False)
        active = rows.exclude(status__in=['RESOLVED', 'CLOSED'])
        now = timezone.now()
        durations = rows.aggregate(response=Avg(F('first_response_at')-F('created_at')),
                                  resolution=Avg(F('resolved_at')-F('created_at')),
                                  average_satisfaction=Avg('satisfaction'), ratings=Count('satisfaction'))
        return Response({'total': rows.count(), 'open': active.count(),
            'response_overdue': active.filter(first_response_at__isnull=True, first_response_due_at__lte=now).count(),
            'resolution_overdue': active.filter(resolution_due_at__lte=now).count(),
            'mean_response_minutes': durations['response'].total_seconds()/60 if durations['response'] else None,
            'mean_resolution_minutes': durations['resolution'].total_seconds()/60 if durations['resolution'] else None,
            'mean_satisfaction': durations['average_satisfaction'], 'ratings': durations['ratings'],
            'by_status': list(rows.values('status').annotate(count=Count('pk')).order_by('status')), 'as_of': now})
