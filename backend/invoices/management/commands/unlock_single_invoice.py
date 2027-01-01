"""Deprecated direct unlock command; financial correction must be controlled.

This command retains its argument contract but never clears financial locks,
changes approval state, or invents an actor. Retired ERP endpoints are not a
replacement for an authorized correction/reversal workflow.
"""
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Direct financial unlocking is disabled; use an audited correction or reversal'

    def add_arguments(self, parser):
        parser.add_argument('--invoice', type=str, required=True, help='Invoice UUID')
        parser.add_argument('--reason', type=str, default='', help='Correction reason')

    def handle(self, *args, **options):
        raise CommandError(
            'Direct financial unlocking is disabled. Use an authorized, audited correction or reversal; '
            'this command never releases financial locks.'
        )
