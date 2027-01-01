"""Company chart, fiscal calendar and manual posting through the existing ledger."""
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.browser_sessions import NoStoreAuth
from accounts.models import Membership
from accounts.permissions import HasTenantMembership
from accounts.workspace_access import workspace_is_operational
from audit.models import AuditLog
from operations.models import BulkJob
from tenants.models import Branch, LegalCompany
from .guards import lock_books
from .models import Account, CompanyBook, FiscalPeriod, JournalEntry, JournalEntryLine, AccountType
from .services import create_journal_entry
from .recovery import JOURNAL_RECOVERY, draft_fingerprint


class CompanyBookAction(serializers.Serializer):
    action = serializers.ChoiceField(choices=['account', 'update_account', 'period', 'activate', 'close', 'reopen', 'lock', 'post', 'opening', 'post_recovered'])
    reason = serializers.CharField(min_length=8, max_length=500)


class AccountInput(serializers.Serializer):
    code = serializers.SlugField(max_length=20)
    name = serializers.CharField(max_length=200)
    account_type = serializers.ChoiceField(choices=AccountType.choices)
    parent_id = serializers.UUIDField(required=False, allow_null=True)


class AccountUpdate(serializers.Serializer):
    account_id = serializers.UUIDField()
    expected_updated_at = serializers.DateTimeField()
    name = serializers.CharField(max_length=200)
    is_active = serializers.BooleanField()


class PeriodInput(serializers.Serializer):
    name = serializers.CharField(max_length=50)
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    fiscal_year = serializers.IntegerField(min_value=1900, max_value=9999)


class ActivationInput(serializers.Serializer):
    starts_on = serializers.DateField()
    confirm = serializers.BooleanField()


class PeriodAction(serializers.Serializer):
    period_id = serializers.UUIDField()
    expected_status = serializers.ChoiceField(choices=FiscalPeriod.Status.choices)


class PostingLine(serializers.Serializer):
    account_id = serializers.UUIDField()
    debit = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0)
    credit = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0)


class PostingInput(serializers.Serializer):
    branch_id = serializers.UUIDField()
    date = serializers.DateField()
    description = serializers.CharField(max_length=500)
    request_key = serializers.UUIDField()
    lines = PostingLine(many=True, min_length=2, max_length=100)


class OpeningInput(PostingInput):
    evidence_reference = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{7,199}$')
    confirm = serializers.BooleanField()


class RecoveredPostingInput(serializers.Serializer):
    journal_id = serializers.UUIDField()
    fingerprint = serializers.RegexField(r'^[a-f0-9]{64}$')
    confirm = serializers.BooleanField()


def validated(serializer, data):
    form = serializer(data=data)
    form.is_valid(raise_exception=True)
    return form.validated_data


def lock_company_for_write(request, company, roles):
    try:
        tenant = lock_books(company.tenant_id)
    except ModelValidationError as error:
        raise ValidationError(error.messages) from error
    membership = Membership.objects.select_for_update(of=('self',)).filter(pk=request.membership.pk, tenant=tenant, user=request.user,
        user__is_active=True, is_active=True, branch_scope_enabled=False, role__in=roles).first()
    if not membership or not workspace_is_operational(tenant):
        raise PermissionDenied('Current unrestricted access is required to change company books.')
    company.refresh_from_db()
    if not company.is_active:
        raise ValidationError('The legal company is inactive.')
    return membership


class CompanyBooks(NoStoreAuth, APIView):
    permission_classes = [HasTenantMembership]

    def company(self, request, company_id):
        if not request.headers.get('X-Workspace') or request.membership.branch_scope_enabled:
            raise PermissionDenied('Select a workspace and use an unrestricted finance membership.')
        return get_object_or_404(LegalCompany, pk=company_id, tenant=request.tenant)

    def get(self, request, company_id):
        company = self.company(request, company_id)
        book = CompanyBook.objects.filter(pk=company.pk).first()
        section = request.query_params.get('section', 'chart')
        if section not in {'chart', 'calendar', 'trial-balance', 'recovered'}:
            raise ValidationError('Choose the chart, calendar, trial balance or recovered drafts.')
        from config.workspace_registers import WorkspaceRegisterPagination
        paginator = WorkspaceRegisterPagination()
        if section == 'recovered':
            if request.membership.role != 'OWNER':
                raise PermissionDenied('Only a workspace owner can review recovered journals.')
            rows = BulkJob.objects.filter(tenant=request.tenant, operation=JOURNAL_RECOVERY,
                result__company_id=str(company.pk)).order_by('-created_at', '-pk')
            page = paginator.paginate_queryset(rows, request)
            entries = {str(row.pk): row for row in JournalEntry.objects.filter(tenant=request.tenant, branch__legal_company=company,
                pk__in=[job.result['journal_id'] for job in page])}
            return paginator.get_paginated_response([{
                'id': job.result['journal_id'], 'entry_number': job.result['entry_number'], 'date': job.result['date'],
                'currency': job.result['currency'], 'total_debit': job.result['total_debit'],
                'status': entries[job.result['journal_id']].status if job.result['journal_id'] in entries else 'MISSING',
                'fingerprint': job.preview['draft_fingerprint'],
            } for job in page])
        if section == 'chart':
            rows = Account.objects.filter(legal_company=company).order_by('code', 'pk').values('id', 'code', 'name', 'account_type', 'parent_id', 'is_active', 'updated_at')
        elif section == 'calendar':
            rows = FiscalPeriod.objects.filter(legal_company=company).order_by('-period_start', 'pk').values('id', 'name', 'period_start', 'period_end', 'fiscal_year', 'status')
        else:
            as_of = serializers.DateField().run_validation(request.query_params.get('as_of'))
            if not book or as_of < book.starts_on:
                raise ValidationError('Choose a date on or after company book activation.')
            rows = JournalEntryLine.objects.filter(tenant=request.tenant, account__legal_company=company,
                account__tenant=request.tenant, journal_entry__tenant=request.tenant, journal_entry__book_company=company,
                journal_entry__book_currency=company.currency, journal_entry__date__range=(book.starts_on, as_of),
                journal_entry__status__in=['POSTED', 'REVERSED']).values('account__code', 'account__name', 'account_id').annotate(
                    debit=Sum('debit'), credit=Sum('credit')).order_by('account__code', 'account_id')
            page = paginator.paginate_queryset(rows, request)
            response = paginator.get_paginated_response([{'id': row['account_id'], 'code': row['account__code'],
                'name': row['account__name'], 'debit': format(row['debit'], '.2f'), 'credit': format(row['credit'], '.2f'),
                'net': format(row['debit']-row['credit'], '.2f')} for row in page])
            response.data.update(currency=company.currency, as_of=as_of, starts_on=book.starts_on)
            return response
        response = paginator.get_paginated_response(list(paginator.paginate_queryset(rows, request)))
        response.data.update(starts_on=book.starts_on if book else None, currency=company.currency,
                             can_manage=request.membership.role in {'OWNER', 'FINANCE'}, can_activate=request.membership.role == 'OWNER')
        return response

    @transaction.atomic
    def post(self, request, company_id):
        company = self.company(request, company_id)
        membership = lock_company_for_write(request, company, {'OWNER', 'FINANCE'})
        action = validated(CompanyBookAction, request.data)
        operation = action['action']
        try:
            if operation == 'account':
                data = validated(AccountInput, request.data)
                parent_id = data.pop('parent_id', None)
                if Account.objects.filter(legal_company=company, code=data['code']).exists():
                    raise ValidationError('This account code already exists in the company chart.')
                parent = get_object_or_404(Account, pk=parent_id, legal_company=company) if parent_id else None
                row = Account.objects.create(tenant=company.tenant, legal_company=company, parent=parent, created_by=request.user, **data)
            elif operation == 'update_account':
                data = validated(AccountUpdate, request.data)
                row = get_object_or_404(Account, pk=data['account_id'], legal_company=company)
                if row.updated_at != data['expected_updated_at']:
                    return Response({'detail': 'The account changed. Reload before saving.'}, status=409)
                if not data['is_active'] and row.children.filter(is_active=True).exists():
                    raise ValidationError('Deactivate child accounts before deactivating their parent.')
                if data['is_active'] and row.parent_id and not row.parent.is_active:
                    raise ValidationError('Reactivate the parent account first.')
                row.name, row.is_active = data['name'], data['is_active']
                row.save(update_fields=['name', 'is_active', 'updated_at'])
            elif operation == 'period':
                data = validated(PeriodInput, request.data)
                if FiscalPeriod.objects.filter(legal_company=company, name=data['name']).exists():
                    raise ValidationError('This period name already exists in the company calendar.')
                row = FiscalPeriod.objects.create(tenant=company.tenant, legal_company=company, **data)
            elif operation == 'activate':
                if membership.role != 'OWNER':
                    raise PermissionDenied('Only an unrestricted workspace owner can activate company books.')
                data = validated(ActivationInput, request.data)
                start = data['starts_on']
                if not data['confirm'] or CompanyBook.objects.filter(pk=company.pk).exists():
                    raise ValidationError('Confirm a new company book activation.')
                if not FiscalPeriod.objects.filter(legal_company=company, period_start=start, status='OPEN').exists():
                    raise ValidationError('Start the books on the first day of an open company fiscal period.')
                if not Account.objects.filter(legal_company=company, is_active=True, normal_balance='DEBIT').exists() or not Account.objects.filter(legal_company=company, is_active=True, normal_balance='CREDIT').exists():
                    raise ValidationError('Configure active debit and credit accounts before activation.')
                if JournalEntry.objects.filter(branch__legal_company=company, date__gte=start).exclude(status='VOIDED').exists():
                    raise ValidationError('Choose a cutover after existing journals or resolve outstanding drafts first.')
                row = CompanyBook.objects.create(legal_company=company, starts_on=start)
            elif operation in {'post', 'opening'}:
                opening = operation == 'opening'
                if opening and membership.role != 'OWNER':
                    raise PermissionDenied('Only an owner can approve the opening journal.')
                data = validated(OpeningInput if opening else PostingInput, request.data)
                row, created = self.post_journal(request, company, data, opening=opening)
                if not created:
                    return Response({'id': str(row.pk), 'status': row.status})
            elif operation == 'post_recovered':
                if membership.role != 'OWNER':
                    raise PermissionDenied('Only a workspace owner can post a recovered journal.')
                data = validated(RecoveredPostingInput, request.data)
                job = get_object_or_404(BulkJob, operation=JOURNAL_RECOVERY, tenant=request.tenant,
                    result__company_id=str(company.pk), result__journal_id=str(data['journal_id']))
                row = get_object_or_404(JournalEntry, pk=data['journal_id'], tenant=request.tenant, branch__legal_company=company)
                if not data['confirm'] or data['fingerprint'] != job.preview['draft_fingerprint']:
                    raise ValidationError('Confirm the reviewed recovery draft.')
                if row.status == 'POSTED':
                    return Response({'id': str(row.pk), 'status': row.status})
                if draft_fingerprint(row) != job.preview['draft_fingerprint']:
                    return Response({'detail': 'The recovery draft differs from the backup.'}, status=409)
                if not row.branch.active or company.currency != job.result['currency']:
                    raise ValidationError('The original branch and book currency must remain available.')
                from .posting import post_entry
                post_entry(row, request.user, recovery_approved=True)
            else:
                data = validated(PeriodAction, request.data)
                row = get_object_or_404(FiscalPeriod, pk=data['period_id'], legal_company=company)
                if row.status != data['expected_status']:
                    return Response({'detail': 'The fiscal period changed. Reload before reviewing.'}, status=409)
                if operation in {'lock', 'reopen'} and membership.role != 'OWNER':
                    raise PermissionDenied('Only an owner can lock or reopen a company fiscal period.')
                getattr(row, operation)(request.user)
        except ModelValidationError as error:
            raise ValidationError(error.messages) from error
        except ValueError as error:
            raise ValidationError(str(error)) from error
        AuditLog.objects.create(tenant=company.tenant, actor=request.user, action='COMPANY_BOOK_'+operation.upper(),
            object_type=type(row).__name__, object_id=str(row.pk), metadata={'company': str(company.pk), 'reason': action['reason']})
        return Response({'id': str(row.pk), 'status': getattr(row, 'status', None)}, status=201)

    def post_journal(self, request, company, data, *, opening=False):
        book = get_object_or_404(CompanyBook, pk=company.pk)
        if data['date'] < book.starts_on:
            raise ValidationError('This date precedes company book activation.')
        branch = get_object_or_404(Branch, tenant=company.tenant, legal_company=company, active=True, pk=data['branch_id'])
        source = 'CompanyOpeningPosting' if opening else 'CompanyManualPosting'
        reference = data.get('evidence_reference', '')
        if opening and (not data['confirm'] or data['date'] != book.starts_on):
            raise ValidationError('Confirm the reviewed opening balances on the company book start date.')
        existing = JournalEntry.objects.filter(tenant=company.tenant, source_object_type=source, source_object_id=data['request_key']).first()
        if existing:
            submitted = [(row['account_id'], row['debit'], row['credit']) for row in data['lines']]
            saved = list(existing.lines.order_by('line_number').values_list('account_id', 'debit', 'credit'))
            if (existing.branch_id != branch.pk or existing.date != data['date'] or existing.description != data['description']
                    or existing.reference != reference or saved != submitted):
                raise ValidationError('The request key identifies another journal.')
            return existing, False
        if opening and JournalEntry.objects.filter(tenant=company.tenant, book_company=company,
                source=JournalEntry.Source.OPENING_BALANCE).exists():
            raise ValidationError('This company already has an opening journal. Use a reviewed correction for changes.')
        accounts = Account.objects.filter(legal_company=company, is_active=True).in_bulk({line['account_id'] for line in data['lines']})
        if any(line['account_id'] not in accounts for line in data['lines']):
            raise ValidationError('Choose active accounts in this company chart.')
        lines = [{'account': accounts[line['account_id']], 'debit': line['debit'], 'credit': line['credit']} for line in data['lines']]
        entry = create_journal_entry(company.tenant, branch, data['date'], data['description'], reference, lines,
            source=JournalEntry.Source.OPENING_BALANCE if opening else JournalEntry.Source.MANUAL, created_by=request.user)
        entry.source_object_type, entry.source_object_id = source, data['request_key']
        entry.save(update_fields=['source_object_type', 'source_object_id'])
        return entry.post(request.user), True
