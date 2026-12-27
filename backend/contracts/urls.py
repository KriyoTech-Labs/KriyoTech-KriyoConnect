from django.urls import path

from .api import ContractDetail, Contracts, Amendments, AmendmentDetail, TariffMappings
from .document_api import ContractDocuments, ContractDocumentDownload

app_name = "contracts"
urlpatterns = [
    path("", Contracts.as_view(), name="contract_list"),
    path("<uuid:pk>", ContractDetail.as_view(), name="contract_detail"),
    path("<uuid:pk>/amendments", Amendments.as_view(), name="contract_amendments"),
    path("<uuid:pk>/amendments/<int:amendment_id>", AmendmentDetail.as_view(), name="contract_amendment_detail"),
    path("<uuid:pk>/tariff-mappings", TariffMappings.as_view(), name="contract_tariff_mappings"),
    path("<uuid:pk>/documents", ContractDocuments.as_view(), name="contract_documents"),
    path("<uuid:pk>/documents/<uuid:document_id>/download", ContractDocumentDownload.as_view(), name="contract_document_download"),
]
