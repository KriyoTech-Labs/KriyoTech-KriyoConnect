"""Run targeted reporting regressions in a disposable local PostgreSQL database.

From backend: .venv/Scripts/python.exe scripts/test_erp_reporting.py
No production schema or data is changed. The default synchronizes model schema;
--with-migrations replays historical migrations in the disposable database.
--report=UPPERCASE_NAME preserves a named outcome snapshot.
"""
import os
from pathlib import Path
import sys
import uuid
import json
import socket
import tempfile
import faulthandler
import re
import time


def main():
    backend = Path(__file__).resolve().parents[1]
    os.chdir(backend)
    sys.path.insert(0, str(backend))
    os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
    os.environ.pop('DJANGO_TEST_SQLITE', None)
    os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    # Never deliver tests to a running worker or real SMTP/storage provider.
    os.environ['CELERY_BROKER_URL'] = 'memory://'
    os.environ['REDIS_URL'] = 'memory://'
    os.environ['EMAIL_BACKEND'] = 'django.core.mail.backends.locmem.EmailBackend'
    import django

    django.setup()
    from django.conf import settings
    from django.db import connections
    import pytest

    config = connections['default'].settings_dict
    if config['ENGINE'] != 'django.db.backends.postgresql' or config['HOST'] not in {'localhost', '127.0.0.1', '::1'}:
        raise SystemExit('This runner requires a local PostgreSQL database configuration.')
    test_name = f'test_erp_reporting_{uuid.uuid4().hex[:12]}'
    config['TEST']['NAME'] = test_name
    settings.DATABASES['default']['TEST']['NAME'] = test_name
    targets = sys.argv[1:] or ['ledger/test_reporting.py', 'config/test_workspace_registers.py']
    report_name = None
    for target in list(targets):
        if target.startswith('--report='):
            report_name = target.split('=', 1)[1]
            if not re.fullmatch(r'[A-Z][A-Z0-9_]{0,70}', report_name):
                raise SystemExit('Report names must contain uppercase letters, digits and underscores.')
            targets.remove(target)
    after = '--baseline-after' in targets
    if after:
        targets.remove('--baseline-after')
    baseline = '--baseline' in targets or after
    if baseline:
        if '--baseline' in targets:
            targets.remove('--baseline')
        targets = targets or ['.']
    migrations = '--with-migrations' in targets
    if migrations:
        targets.remove('--with-migrations')
        # Record setup progress without SQL parameters, credentials or test data.
        diagnostics = backend.parent / 'output' / 'erp'
        diagnostics.mkdir(parents=True, exist_ok=True)
        trace = (diagnostics / 'migration-stack.log').open('w', encoding='utf-8')
        faulthandler.dump_traceback_later(60, repeat=True, file=trace)
        from django.db.migrations.executor import MigrationExecutor
        original_init = MigrationExecutor.__init__
        progress_file = diagnostics / 'migration-progress.log'
        progress_file.write_text('Migration-backed setup started\n', encoding='utf-8')
        started = time.monotonic()
        def executor_init(executor, connection, progress_callback=None):
            def progress(action, *args):
                with progress_file.open('a', encoding='utf-8') as log:
                    label = str(args[0]) if args else ''
                    log.write(f'{time.monotonic() - started:.1f}s {action} {label}\n')
                if progress_callback:
                    progress_callback(action, *args)
            original_init(executor, connection, progress_callback=progress)
        MigrationExecutor.__init__ = executor_init
    settings.CELERY_BROKER_URL = 'memory://'
    settings.CELERY_RESULT_BACKEND = 'cache+memory://'
    from config.celery import app
    app.conf.broker_url = 'memory://'
    app.conf.result_backend = 'cache+memory://'
    # Allow the disposable PostgreSQL server; block unmocked provider traffic.
    connect = socket.socket.connect
    def local_connect(sock, address):
        if isinstance(address, tuple) and address[0] not in {'127.0.0.1', 'localhost', '::1'}:
            raise RuntimeError('External network access is disabled in the ERP test runner.')
        return connect(sock, address)
    socket.socket.connect = local_connect
    class Results:
        def __init__(self):
            self.reports = []
        def pytest_runtest_call(self, item):
            if migrations:
                faulthandler.cancel_dump_traceback_later()
        def pytest_runtest_logreport(self, report):
            if report.when == 'call' or report.failed or report.skipped:
                row = {'nodeid': report.nodeid, 'phase': report.when, 'outcome': report.outcome}
                crash = getattr(report.longrepr, 'reprcrash', None) if report.failed else None
                if crash:
                    row['failure_location'] = f'{Path(crash.path).name}:{crash.lineno}'
                    match = re.match(r'([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|DoesNotExist))\b', crash.message)
                    row['failure_type'] = match.group(1) if match else 'AssertionError'
                self.reports.append(row)
        def pytest_sessionfinish(self, session, exitstatus):
            if baseline or report_name:
                label = 'AFTER' if after else 'BEFORE'
                name = report_name or f'TEST_BASELINE_{label}'
                output = backend.parent / 'docs' / 'erp' / f'{name}.json'
                output.write_text(json.dumps({'collected': session.testscollected,
                    'exit_code': int(exitstatus), 'database': 'isolated PostgreSQL',
                    'test_database': test_name, 'migrations': migrations, 'results': self.reports}, indent=2), encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='erp-tests-') as media:
        settings.MEDIA_ROOT = media
        settings.STORAGE_BACKEND = 'local'
        for namespace in ('CONTRACTS', 'CLAIMS', 'CLINICAL'):
            setattr(settings, f'{namespace}_PRIVATE_ROOT', str(Path(media) / namespace.lower()))
        settings.STORAGES = {'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                            'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}}
        try:
            return pytest.main(['-p', 'django', '-q',
                               *([] if migrations else ['--nomigrations']), '--tb=line', '--show-capture=no', *targets],
                               plugins=[Results()])
        finally:
            if migrations:
                faulthandler.cancel_dump_traceback_later()
                trace.close()


if __name__ == '__main__':
    raise SystemExit(main())
