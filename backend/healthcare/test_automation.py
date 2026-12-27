import pytest
from django.utils import timezone

from accounts.models import Membership
from .models import MedicalAsset
from .tests import client_for, grant, workspace

pytestmark = pytest.mark.django_db
URL = "/api/v1/healthcare/"


def test_automation_replays_and_department_revocation(workspace):
    tenant, branch, owner, user = workspace
    finance, reviewer = client_for(tenant, "FINANCE", branch, scoped=True)
    member = Membership.objects.get(user=reviewer)
    MedicalAsset.objects.create(branch=branch, department="diagnostics", name="QA monitor",
        category="monitor", serial_number="QA-01", asset_tag="QA-01", next_maintenance=timezone.localdate())
    payload = {"department": "diagnostics", "name": "Review maintenance", "trigger": "MAINTENANCE_DUE", "assignee": member.pk}
    response = owner.post(URL + "automation", payload, format="json")
    assert response.status_code == 201, response.data
    endpoint = URL + f"automation/{response.data['id']}"
    assert owner.post(endpoint, {}, format="json").data == {"created": 1}
    assert owner.post(endpoint, {}, format="json").data == {"created": 0}
    tasks = finance.get(URL + "automation/tasks").data["results"]
    assert len(tasks) == 1
    task = tasks[0]
    completion = URL + f"automation/tasks/{task['id']}"
    assert owner.patch(completion, {"version": 1, "reference": "QA-REVIEW"}, format="json").status_code == 403
    assert finance.patch(completion, {"version": 1, "reference": "QA-REVIEW"}, format="json").status_code == 200
    assert finance.patch(completion, {"version": 1, "reference": "QA-REPLAY"}, format="json").status_code == 400
    assert owner.put(URL + f"department-access/{member.pk}", {"restricted": True, "grants": []}, format="json").status_code == 204
    assert finance.get(URL + "automation/tasks").data["count"] == 0
    assert owner.post(endpoint, {}, format="json").data == {"created": 0}
    assert owner.patch(endpoint, {"enabled": False}, format="json").status_code == 200
    assert owner.get(URL + "automation").data["results"][0]["enabled"] is False

