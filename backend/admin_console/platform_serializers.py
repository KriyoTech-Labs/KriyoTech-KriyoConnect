from rest_framework import serializers

from .platform_access import CAPABILITIES


class PaginationSerializer(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=25)


class ProvisionOrganizationSerializer(serializers.Serializer):
    company_name = serializers.CharField(max_length=200)
    owner_name = serializers.CharField(max_length=150)
    owner_email = serializers.EmailField()
    plan_id = serializers.UUIDField()


class CapabilityChangeSerializer(serializers.Serializer):
    staff_id = serializers.IntegerField(min_value=1)
    capability = serializers.ChoiceField(choices=sorted(CAPABILITIES))
    allowed = serializers.BooleanField()
    reason = serializers.CharField(min_length=8, max_length=500)


class SupportRequestSerializer(serializers.Serializer):
    tenant_id = serializers.UUIDField()
    justification = serializers.CharField(min_length=12, max_length=500)
    minutes = serializers.IntegerField(min_value=5, max_value=60, default=30)


class SupportDecisionSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()
    approve = serializers.BooleanField()
