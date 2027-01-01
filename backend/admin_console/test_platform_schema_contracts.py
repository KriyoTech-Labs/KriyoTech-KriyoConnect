from drf_spectacular.generators import SchemaGenerator
from .platform_urls import urlpatterns


def test_lifecycle_contracts_publish_typed_revision_payment_and_evidence_fields():
    schema = SchemaGenerator(patterns=urlpatterns).get_schema(public=True)
    definitions = schema['components']['schemas']
    def request_schema(path, method):
        reference = schema['paths'][path][method]['requestBody']['content']['application/json']['schema']['$ref']
        return definitions[reference.rsplit('/', 1)[-1]]
    transition = request_schema('/organizations/{tenant_id}/subscription-transitions', 'post')['properties']
    assert transition['target_version_id']['type'] == 'integer'
    profile = request_schema('/organizations/{tenant_id}/profile', 'put')
    assert 'revision' in profile['required'] and 'reason' in profile['required']
    privacy = request_schema('/privacy-requests/{case_id}', 'patch')['properties']
    assert privacy['revision']['type'] == 'integer'
    assert 'identity_reference' in privacy and 'completion_evidence' in privacy
    template = request_schema('/notification-templates', 'put')['properties']
    assert template['enabled']['type'] == 'boolean' and template['confirm']['type'] == 'boolean'
