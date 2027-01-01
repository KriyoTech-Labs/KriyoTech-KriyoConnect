"""Fixture-only controls, never included by the application's normal URL configuration."""
import json
import os
from pathlib import Path
from django.core import mail
from django.http import JsonResponse, HttpResponseForbidden
from django.urls import include, path
from django.views.decorators.csrf import csrf_exempt
from healthcare.frontdesk_tasks import send_patient_reminders


@csrf_exempt
def frontdesk_fixture(request):
    seed_path = Path(os.environ["INSURANCE_BROWSER_SEED"]).resolve()
    runtime = Path(__file__).resolve().parents[3] / ".dev-runtime"
    if not seed_path.is_relative_to(runtime.resolve()):
        return HttpResponseForbidden()
    seed = json.loads(seed_path.read_text())
    if request.headers.get("Authorization") != "Bearer "+seed["maker"]["token"]:
        return HttpResponseForbidden()
    if request.method == "POST":
        if request.path == "/_fixture/cashless":
            from healthcare.cashless_support import send_cashless_followups
            delivered = send_cashless_followups()
        else:
            delivered = send_patient_reminders()
        return JsonResponse({"delivered": delivered})
    return JsonResponse({"emails": [{"subject": item.subject, "body": item.body} for item in getattr(mail, "outbox", [])]})


urlpatterns = [path("_fixture/frontdesk", frontdesk_fixture), path("_fixture/cashless", frontdesk_fixture), path("", include("config.urls"))]
