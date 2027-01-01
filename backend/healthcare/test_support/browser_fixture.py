import json
import os
import sys
import base64
import hashlib
import socketserver
import struct
import threading
from io import BytesIO
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ["DJANGO_SETTINGS_MODULE"] = "healthcare.test_support.browser_settings"
database_path = Path(os.environ["INSURANCE_BROWSER_DB"]).resolve()
runtime_path = Path(__file__).resolve().parents[3] / ".dev-runtime"
seed_path = Path(os.environ["INSURANCE_BROWSER_SEED"]).resolve()
if not database_path.is_relative_to(runtime_path.resolve()) or database_path.exists() or seed_path.exists() or seed_path.parent != database_path.parent:
    raise SystemExit("Use a new disposable database and seed directory inside the workspace .dev-runtime directory.")

import django

django.setup()

from django.core.management import call_command
from django.conf import settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken
from accounts.models import User, Membership
from admin_console.models import Feature, TenantFeatureOverride
from healthcare.claim_models import InsuranceProvider, InsurancePolicy, InsuranceClaim
from ledger.models import Account
from tenants.models import Tenant

call_command("migrate", run_syncdb=True, verbosity=0)
tenant = Tenant.objects.create(name="Synthetic Hospital", workspace_key="claim-browser")
branch = tenant.branches.get(is_default=True)

def actor(role):
    user = User.objects.create_user(username=role, email=f"{role.lower()}@example.invalid")
    Membership.objects.create(tenant=tenant, user=user, role=role)
    return {"id": str(user.pk), "token": str(AccessToken.for_user(user))}

maker, checker = actor("OWNER"), actor("FINANCE")
for key in ("healthcare", "healthcare_claims", "po_grn_matching"):
    feature = Feature.objects.create(key=key, name=key)
    TenantFeatureOverride.objects.create(tenant=tenant, feature=feature, reason="Disposable browser test")
insurer = InsuranceProvider.objects.create(tenant=tenant, code="synthetic-payer", name="Synthetic payer", kind="INSURER")
today = timezone.localdate()
policy = InsurancePolicy.objects.create(branch=branch, department="diagnostics", insurer=insurer,
    member_reference="DEMO-MEMBER", policy_reference="DEMO-POLICY", valid_from=today-timedelta(days=30),
    valid_until=today+timedelta(days=30), verification_reference="DEMO-VERIFICATION")
claim = InsuranceClaim.objects.create(policy=policy, source_reference="DEMO-CLAIM", service_date=today,
    billed_amount=125, contractual_deduction=25, claimed_amount=100,
    evidence={"invoice": "DEMO-INV", "service": "DEMO-SERVICE"})
def account(code, name):
    return str(Account.objects.create(tenant=tenant, branch=branch, code=code, name=name,
                                      account_type="ASSET", normal_balance="DEBIT").pk)
data = {"base": "http://127.0.0.1:8429", "workspace": tenant.workspace_key,
    "branch": str(branch.pk), "claim": str(claim.pk), "cash": account("1001", "Synthetic receipt account"),
    "receivable": account("1201", "Synthetic insurer receivable"), "maker": maker, "checker": checker,
    "today": today.isoformat()}
from rule_reconciliation.tests_universal import make_vendor, make_invoice, make_po_and_grn
vendor = make_vendor(tenant)
make_po_and_grn(tenant, vendor)
invoice = make_invoice(tenant, User.objects.get(pk=maker["id"]), vendor)
invoice.lines.update(uom="EA")
data.update({"vendor": str(vendor.pk), "invoice": str(invoice.pk)})
from reportlab.pdfgen import canvas
buffer = BytesIO()
pdf = canvas.Canvas(buffer)
pdf.drawString(30, 750, "Synthetic insurer commercial tariff evidence - browser fixture")
pdf.save()
document_bytes = buffer.getvalue()
document_digest = hashlib.sha256(document_bytes).digest()

class SyntheticScanner(socketserver.StreamRequestHandler):
    def handle(self):
        if self.rfile.read(10) != b"zINSTREAM\0":
            return
        payload = bytearray()
        while True:
            size = self.rfile.read(4)
            if len(size) != 4:
                return
            length = struct.unpack("!I", size)[0]
            if length == 0:
                break
            payload.extend(self.rfile.read(length))
        # This test fixture accepts only the generated synthetic PDF, never arbitrary uploads.
        clean = hashlib.sha256(payload).digest() == document_digest
        self.wfile.write(b"stream: OK\0" if clean else b"stream: Synthetic fixture only FOUND\0")

scanner = socketserver.TCPServer(("127.0.0.1", 0), SyntheticScanner)
threading.Thread(target=scanner.serve_forever, daemon=True).start()
settings.HR_CLAMD_HOST = "127.0.0.1"
settings.HR_CLAMD_PORT = scanner.server_address[1]
data.update({"insurer": str(insurer.pk), "policy": str(policy.pk),
             "document_base64": base64.b64encode(document_bytes).decode("ascii")})

from cryptography.fernet import Fernet
from healthcare.delivery_models import HealthcareRoleGrant, HealthcarePatient, HealthcarePractitioner, PatientConsent, HealthcareEncounter
from healthcare.hospital_extended_models import HospitalFinanceProfile
from healthcare.hospital_workflows import protected
from hr.models import HREmployee
settings.ERP_CREDENTIALS_KEY = Fernet.generate_key().decode()
settings.CLINICAL_PRIVATE_ROOT = os.environ['INSURANCE_BROWSER_DB'] + '.clinical'
settings.CLAIMS_PRIVATE_ROOT = os.environ['INSURANCE_BROWSER_DB'] + '.claims'
tenant.settings = {'healthcare_modules': {'operations': True, 'advanced': True, 'integrations': True, 'intelligence': True}}
tenant.save(update_fields=['settings'])
profiles = []
for identity, other in [(maker, checker), (checker, maker)]:
    user = User.objects.get(pk=identity['id'])
    member = Membership.objects.get(user=user, tenant=tenant)
    for role, _ in HealthcareRoleGrant._meta.get_field('role').choices:
        HealthcareRoleGrant.objects.create(membership=member, branch=branch, department='diagnostics', role=role)
    employee = HREmployee.objects.create(tenant=tenant, user=user, first_name='Synthetic', last_name=member.role, employee_code=member.role)
    profiles.append(HealthcarePractitioner.objects.create(branch=branch, department='diagnostics', created_by=user, employee=employee,
        specialty='Synthetic hospital acceptance', license_reference='TEST-LICENSE', license_expires=today+timedelta(days=365), verified_by_id=other['id']))
patient = HealthcarePatient.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], reference='HMS-SYNTHETIC-PATIENT', encrypted_details=protected({'display_name':'Synthetic patient'}))
for purpose, _ in PatientConsent._meta.get_field('purpose').choices:
    PatientConsent.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], patient=patient,
        purpose=purpose, reference='TEST-CONSENT', granted=True, expires_on=today+timedelta(days=30))
encounter = HealthcareEncounter.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], patient=patient,
    kind='OPD', admitted_at=timezone.now()-timedelta(days=1), reference='HMS-SYNTHETIC-ENCOUNTER')
accounts = {'cash_id': data['cash'], 'receivable_id': data['receivable']}
for name, kind in [('bank','ASSET'),('revenue','REVENUE'),('deposits','LIABILITY'),('tax','LIABILITY')]:
    accounts[name+'_id'] = Account.objects.create(tenant=tenant, branch=branch, code='HMS-'+name, name='Synthetic '+name, account_type=kind).pk
HospitalFinanceProfile.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], reference='TEST-FINANCE', **accounts)
data['hospital'] = {'patient': str(patient.pk), 'encounter': str(encounter.pk), 'practitioner': str(profiles[0].pk)}

# This disposable fixture has no external payment/email transport. Only the patient
# provider adapter is replaced; billing state changes still use real ERP services.
from healthcare.delivery_models import PractitionerAvailability
from healthcare.hospital_models import HospitalChartEntry
from healthcare.frontdesk_models import PatientPaymentAttempt
from healthcare import frontdesk_payments
settings.RAZORPAY_KEY_ID = 'rzp_test_frontdesk_fixture'
settings.RAZORPAY_KEY_SECRET = 'frontdesk-fixture-checkout-secret'
settings.RAZORPAY_WEBHOOK_SECRET = 'frontdesk-fixture-webhook-secret'
settings.RAZORPAY_API_BASE_URL = 'https://synthetic.invalid/v1'
tenant.settings['healthcare_patient_checkout'] = {'enabled': True, 'key_id': settings.RAZORPAY_KEY_ID, 'reference': 'SYNTHETIC-MERCHANT-APPROVAL'}
tenant.save(update_fields=['settings'])
def fixture_provider(method, path, payload=None):
    if method == 'POST' and path == '/orders':
        return {**payload, 'id': 'order_'+payload['receipt']}
    if path.startswith('/orders/'):
        row = PatientPaymentAttempt.objects.get(order_id=path.rsplit('/', 1)[-1])
        return {'id': row.order_id, 'receipt': row.pk.hex, 'amount': row.amount_minor, 'currency': row.currency}
    if path.startswith('/payments/pay_'):
        row = PatientPaymentAttempt.objects.get(pk=path.rsplit('pay_', 1)[-1])
        return {'id': path.rsplit('/', 1)[-1], 'order_id': row.order_id, 'amount': row.amount_minor, 'currency': row.currency, 'status': 'captured'}
    raise AssertionError('Unexpected synthetic provider request')
frontdesk_payments.razorpay_request = fixture_provider
start = (timezone.now()+timedelta(minutes=45)).replace(second=0, microsecond=0)
PractitionerAvailability.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'],
    practitioner=profiles[0], starts_at=start, ends_at=start+timedelta(hours=1))
report = HospitalChartEntry.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], patient=patient,
    encounter=encounter, practitioner=profiles[0], kind='DISCHARGE', reference='FRONTDESK-REPORT', recorded_at=timezone.now(),
    encrypted_content=protected({'content': 'Synthetic released discharge report'}), status='SIGNED', signed_by_id=maker['id'], signed_at=timezone.now())
data['frontdesk'] = {'starts_at': start.isoformat(), 'ends_at': (start+timedelta(minutes=30)).isoformat(), 'report': str(report.pk)}

# A separate synthetic registration keeps queue acceptance independent of the
# front-desk payment scenario while reusing its actual practitioner services.
from django.contrib.auth.hashers import make_password
from healthcare.frontdesk_models import PatientAccount
flow_user = User.objects.create_user(username='flow-patient', email='flow.patient@example.test', password=None)
flow_patient = HealthcarePatient.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'],
    reference='FLOW-SYNTHETIC-PATIENT', encrypted_details=protected({'display_name': 'Synthetic flow patient'}))
for purpose, _ in PatientConsent._meta.get_field('purpose').choices:
    PatientConsent.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], patient=flow_patient,
        purpose=purpose, reference='FLOW-TEST-CONSENT', granted=True, expires_on=today+timedelta(days=30))
flow_encounter = HealthcareEncounter.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'],
    patient=flow_patient, kind='OPD', admitted_at=timezone.now()-timedelta(hours=1), reference='FLOW-OPD-ENCOUNTER')
PatientAccount.objects.create(patient=flow_patient, user=flow_user, email=flow_user.email, password=make_password('Flow-patient-browser-739!'),
    active=True, verified_by_id=maker['id'], verification_reference='SYNTHETIC-IDENTITY-CHECK', verified_at=timezone.now())
data['flow'] = {'patient': str(flow_patient.pk), 'encounter': str(flow_encounter.pk), 'email': flow_user.email,
    'password': 'Flow-patient-browser-739!', 'second_practitioner': str(profiles[1].pk)}

cashless_patient = HealthcarePatient.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'],
    reference='CASHLESS-SYNTHETIC-PATIENT', encrypted_details=protected({'display_name': 'Synthetic insurance patient'}))
for purpose, _ in PatientConsent._meta.get_field('purpose').choices:
    PatientConsent.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], patient=cashless_patient,
        purpose=purpose, reference='CASHLESS-CONSENT', granted=True, expires_on=today+timedelta(days=30))
from healthcare.delivery_models import HealthcareBed
cashless_bed = HealthcareBed.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], ward='Synthetic ward', room='Insurance fixture room', code='cashless-fixture')
cashless_encounter = HealthcareEncounter.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], patient=cashless_patient,
    kind='IPD', bed=cashless_bed, admitted_at=timezone.now()-timedelta(hours=1), reference='CASHLESS-ENCOUNTER')
cashless_policy = InsurancePolicy.objects.create(branch=branch, department='diagnostics', insurer=insurer, member_reference='CASHLESS-MEMBER',
    policy_reference='CASHLESS-POLICY', valid_from=today-timedelta(days=30), valid_until=today+timedelta(days=365),
    verification_reference='SOURCE-COVERAGE', preauthorization_required=True)
data['cashless'] = {'patient': str(cashless_patient.pk), 'encounter': str(cashless_encounter.pk), 'policy': str(cashless_policy.pk),
    'assignee': str(Membership.objects.get(user_id=maker['id'], tenant=tenant).pk), 'bank': str(accounts['bank_id']), 'receivable': data['receivable']}

discharge_user = User.objects.create_user(username='discharge-patient', email='discharge.patient@example.test', password=None)
discharge_patient = HealthcarePatient.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'],
    reference='DISCHARGE-SYNTHETIC-PATIENT', encrypted_details=protected({'display_name': 'Synthetic discharge patient'}))
for purpose, _ in PatientConsent._meta.get_field('purpose').choices:
    PatientConsent.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], patient=discharge_patient,
        purpose=purpose, reference='DISCHARGE-CONSENT', granted=True, expires_on=today+timedelta(days=30))
discharge_bed = HealthcareBed.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], ward='Synthetic ward', room='Transition room', code='discharge-fixture')
discharge_encounter = HealthcareEncounter.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'],
    patient=discharge_patient, kind='IPD', bed=discharge_bed, admitted_at=timezone.now()-timedelta(hours=1), reference='DISCHARGE-ENCOUNTER')
PatientAccount.objects.create(patient=discharge_patient, user=discharge_user, email=discharge_user.email, password=make_password('Discharge-browser-739!'),
    active=True, verified_by_id=maker['id'], verification_reference='SYNTHETIC-IDENTITY-CHECK', verified_at=timezone.now())
discharge_start = (timezone.now()+timedelta(days=2)).replace(second=0, microsecond=0)
PractitionerAvailability.objects.create(branch=branch, department='diagnostics', created_by_id=maker['id'], practitioner=profiles[0],
    starts_at=discharge_start, ends_at=discharge_start+timedelta(hours=1))
data['discharge'] = {'patient': str(discharge_patient.pk), 'encounter': str(discharge_encounter.pk), 'assignee': data['cashless']['assignee'],
    'email': discharge_user.email, 'password': 'Discharge-browser-739!', 'practitioner': str(profiles[0].pk),
    'starts_at': discharge_start.isoformat(), 'ends_at': (discharge_start+timedelta(minutes=30)).isoformat()}

Path(os.environ["INSURANCE_BROWSER_SEED"]).write_text(json.dumps(data), encoding="utf-8")
call_command("runserver", "127.0.0.1:8429", use_reloader=False, verbosity=0)

