"""
Contract Financial Intelligence Module.

Integrates contract financial data with the existing KriyoConnect payable automation,
invoice processing, and finance infrastructure.

Provides:
- Contract value analysis
- Payment term intelligence
- Cash flow impact assessment
- Duplicate contract detection
- Financial risk scoring
- Integration with invoice and payment systems
"""

import logging
import re
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple

import numpy as np

from django.db.models import Q, Sum, Avg, Count, F
from django.db import transaction
from django.conf import settings

from contracts.models import (
    Contract,
    ContractDocument,
    ContractClause,
    ContractRisk,
    ContractObligation,
    ContractSLA,
    ContractType,
)
from invoices.models import Invoice
from vendors.models import Vendor
from accounts.models import User
from tenants.models import Tenant

logger = logging.getLogger(__name__)

# â”€â”€ Contract Financial Metrics â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

class ContractFinancialMetrics:
    """Computes financial metrics for a contract."""

    def __init__(self, contract: Contract):
        self.contract = contract
        self.tenant = contract.tenant

    def compute_metrics(self) -> Dict[str, Any]:
        """Compute comprehensive financial metrics for the contract."""
        metrics = {
            "contract_value": self._get_contract_value(),
            "currency": self.contract.currency,
            "payment_term_analysis": self._analyze_payment_terms(),
            "cash_flow_impact": self._compute_cash_flow_impact(),
            "duplicate_risk": self._check_duplicate_risk(),
            "financial_risk_score": self._compute_financial_risk_score(),
            "obligation_financial_impact": self._compute_obligation_financial_impact(),
            "sla_financial_potential": self._compute_sla_financial_potential(),
            "comparative_analysis": self._get_comparative_analysis(),
        }
        return metrics

    def _get_contract_value(self) -> Optional[float]:
        """Get the contract value from the contract model."""
        if self.contract.contract_value:
            return float(self.contract.contract_value)
        # Try to extract from document text
        try:
            doc = self.contract.documents.first()
            if doc and doc.extracted_metadata:
                metadata = doc.extracted_metadata
                if "contract_value" in metadata:
                    return float(metadata["contract_value"])
        except Exception:
            pass
        return None

    def _analyze_payment_terms(self) -> Dict[str, Any]:
        """Analyze payment terms for financial intelligence."""
        terms_text = self.contract.payment_terms or ""
        result = {
            "terms_raw": terms_text,
            "payment_type": "To be determined",
            "net_days": None,
            "early_payment_discount": None,
            "payment_frequency": "One-time",
            "cash_flow_key_dates": [],
        }

        if not terms_text:
            return result

        terms_lower = terms_text.lower()

        # Detect payment type
        if any(kw in terms_lower for kw in ["net 30", "net 60", "net 90"]):
            result["payment_type"] = "Net terms"
            # Extract net days
            match = re.search(r"net\s*(\d+)", terms_lower)
            if match:
                result["net_days"] = int(match.group(1))
        elif any(kw in terms_lower for kw in ["monthly", "monthly in arrears"]):
            result["payment_type"] = "Monthly recurring"
            result["payment_frequency"] = "Monthly"
        elif any(kw in terms_lower for kw in ["quarterly", "per quarter"]):
            result["payment_type"] = "Quarterly recurring"
            result["payment_frequency"] = "Quarterly"
        elif any(kw in terms_lower for kw in ["annual", "per year", "per annum"]):
            result["payment_type"] = "Annual recurring"
            result["payment_frequency"] = "Annual"
        elif any(kw in terms_lower for kw in ["one-time", "single payment"]):
            result["payment_type"] = "One-time"
        else:
            result["payment_type"] = "Custom terms"

        # Detect early payment discount (e.g., 2/10 net 30)
        discount_match = re.search(r"(\d+)\/(\d+)\s*net", terms_lower)
        if discount_match:
            result["early_payment_discount"] = {
                "discount_percent": float(discount_match.group(1)),
                "discount_period_days": int(discount_match.group(2)),
                "full_payment_term": re.search(r"net\s*(\d+)", terms_lower)
                .group(1) if re.search(r"net\s*(\d+)", terms_lower) else "unknown",
            }

        # Extract key cash flow dates
        cash_flow_dates = []
        # Look for payment due dates
        date_patterns = [
            r"due\s+on\s+([A-Za-z]+\s+\d{1,2},?\s*\d{4})",
            r"payable\s+on\s+([A-Za-z]+\s+\d{1,2},?\s*\d{4})",
            r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}",
        ]
        for pattern in date_patterns:
            for match in re.finditer(pattern, terms_text):
                cash_flow_dates.append(match.group())

        result["cash_flow_key_dates"] = cash_flow_dates[:5]  # Limit to 5

        return result

    def _compute_cash_flow_impact(self) -> Dict[str, Any]:
        """Compute cash flow impact of the contract."""
        value = self._get_contract_value()
        if value is None:
            return {
                "total_value": 0,
                "annualized_value": 0,
                "monthly_cash_flow": 0,
                "payment_timing": "Unknown",
                "cash_flow_profile": "flat",
            }

        # Get payment terms analysis
        terms_analysis = self._analyze_payment_terms()
        net_days = terms_analysis.get("net_days")
        payment_freq = terms_analysis.get("payment_frequency", "One-time")

        # Annualize based on frequency
        if payment_freq == "Monthly":
            annualized = value / 12 * 12  # If it's annual value for monthly payments
        elif payment_freq == "Quarterly":
            annualized = value / 4 * 4
        elif payment_freq == "Annual":
            annualized = value
        else:
            # Assume one-time or spread over contract term
            # Get expiry date to compute term length
            expiry = self.contract.expiry_date
            effective = self.contract.effective_date
            if expiry and effective:
                term_months = (expiry - effective).days / 30.44
                if term_months > 0:
                    annualized = value / term_months * 12
                else:
                    annualized = value
            else:
                annualized = value

        # Compute monthly cash flow
        if net_days and value:
            # Simple daily estimate for cash flow timing
            monthly_cash_flow = value / 12 if payment_freq == "One-time" else annualized / 12
            payment_timing = f"Net {net_days} days"
        else:
            monthly_cash_flow = annualized / 12 if annualized else 0
            payment_timing = payment_freq

        # Determine cash flow profile
        if net_days and int(net_days) <= 30:
            cash_flow_profile = "accelerated"  # Early payment
        elif net_days and int(net_days) <= 90:
            cash_flow_profile = "standard"
        else:
            cash_flow_profile = "delayed"  # Late payment terms

        return {
            "total_value": value,
            "annualized_value": round(annualized, 2),
            "monthly_cash_flow": round(monthly_cash_flow, 2),
            "payment_timing": payment_timing,
            "cash_flow_profile": cash_flow_profile,
            "net_days": net_days,
            "payment_frequency": payment_freq,
        }

    def _check_duplicate_risk(self) -> Dict[str, Any]:
        """Check for duplicate or similar contracts."""
        try:
            # Search for contracts with similar counterparty and terms
            counterparty = self.contract.counterparty or ""
            if not counterparty:
                return {
                    "is_duplicate": False,
                    "similar_contracts": [],
                    "risk_score": 0,
                    "note": "No counterparty to check against",
                }

            # Find contracts with same counterparty
            similar = Contract.objects.filter(
                tenant=self.tenant,
                counterparty__icontains=counterparty,
            ).exclude(pk=self.contract.pk)

            # Simple similarity check based on counterparty + value range
            similar_contracts = []
            for c in similar:
                c_value = c.contract_value or 0
                our_value = self.contract.contract_value or 0
                # If both have values and are within 50%, or both are null
                if (c_value > 0 and our_value > 0 and abs(c_value - our_value) / max(c_value, our_value) < 0.5) or \
                   (c_value == 0 and our_value == 0):
                    similar_contracts.append({
                        "contract_number": c.contract_number,
                        "title": c.title,
                        "value": c_value,
                        "currency": c.currency,
                        "status": c.status,
                    })

            # Sort by similarity (value proximity first)
            similar_contracts.sort(key=lambda x: x.get("value", 0))

            # Determine risk score
            risk_score = 0
            if len(similar_contracts) > 3:
                risk_score += 0.3
            if similar_contracts and self.contract.contract_value:
                risk_score += 0.3
            if any(s.get("status") == "DRAFT" for s in similar_contracts):
                risk_score += 0.2

            risk_score = min(risk_score, 1.0)

            return {
                "is_duplicate": len(similar_contracts) > 2,
                "similar_contracts": similar_contracts[:10],
                "risk_score": round(risk_score, 2),
                "note": f"Found {len(similar_contracts)} similar contracts with {counterparty}",
            }
        except Exception as e:
            logger.error(f"Duplicate check error: {e}")
            return {
                "is_duplicate": False,
                "similar_contracts": [],
                "risk_score": 0,
                "note": f"Error during duplicate check: {str(e)[:100]}",
            }

    def _compute_financial_risk_score(self) -> Dict[str, Any]:
        """Compute overall financial risk score for the contract (0.0 - 1.0)."""
        risk_factors = {
            "unlimited_liability": 0.0,
            "excessive_penalties": 0.0,
            "missing_terms": 0.0,
            "high_value": 0.0,
            "one_sided_obligations": 0.0,
        }

        # Check for unlimited liability risk
        try:
            doc = self.contract.documents.first()
            if doc and doc.extracted_metadata:
                full_text = doc.extracted_metadata.get("full_text", "")
                if full_text:
                    # Check for unlimited liability patterns
                    unlimited_patterns = [
                        r"unlimited.*liability",
                        r"without.*limit.*liability",
                    ]
                    for pattern in unlimited_patterns:
                        if re.search(pattern, full_text, re.IGNORECASE):
                            risk_factors["unlimited_liability"] = 0.3
                            break
        except Exception:
            pass

        # Check for excessive penalties
        try:
            doc = self.contract.documents.first()
            if doc and doc.extracted_metadata:
                full_text = doc.extracted_metadata.get("full_text", "")
                if full_text:
                    penalty_patterns = [
                        r"liquidated damages",
                        r"penalty[^\n]{0,100}percentage",
                    ]
                    for pattern in penalty_patterns:
                        if re.search(pattern, full_text, re.IGNORECASE):
                            risk_factors["excessive_penalties"] = 0.2
                            break
        except Exception:
            pass

        # Check for high value (threshold: > 100,000 INR)
        value = self._get_contract_value()
        if value and value > 100000:
            risk_factors["high_value"] = 0.1
        elif value and value > 500000:
            risk_factors["high_value"] = 0.2
        elif value and value > 1000000:
            risk_factors["high_value"] = 0.3

        # Check for missing key terms
        try:
            doc = self.contract.documents.first()
            if doc and doc.extracted_metadata:
                full_text = doc.extracted_metadata.get("full_text", "")
                if full_text:
                    missing_term_count = 0
                    for term in ["effective date", "expiry date", "payment terms", "liability cap"]:
                        if term.lower() not in full_text.lower():
                            missing_term_count += 1
                    # Normalize: 4 terms max, each contributes 0.1
                    risk_factors["missing_terms"] = min(missing_term_count * 0.1, 0.4)
        except Exception:
            pass

        # Check for one-sided obligations
        try:
            clauses = self.contract.clauses.all()
            one_sided_keywords = ["buyer shall", "customer must", "lessee shall"]
            for clause in clauses:
                clause_text = clause.clause_text.lower()
                for kw in one_sided_keywords:
                    if kw in clause_text:
                        risk_factors["one_sided_obligations"] = 0.2
                        break
        except Exception:
            pass

        # Compute weighted total score
        weights = {
            "unlimited_liability": 0.3,
            "excessive_penalties": 0.2,
            "missing_terms": 0.15,
            "high_value": 0.1,
            "one_sided_obligations": 0.25,
        }

        total_score = sum(
            risk_factors[k] * weights[k] for k in risk_factors.keys()
        )

        # Determine risk level
        if total_score >= 0.5:
            risk_level = "CRITICAL"
        elif total_score >= 0.3:
            risk_level = "HIGH"
        elif total_score >= 0.15:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        return {
            "score": round(total_score, 2),
            "risk_level": risk_level,
            "factor_breakdown": {k: round(v, 2) for k, v in risk_factors.items()},
            "weights": {k: round(v, 2) for k, v in weights.items()},
        }

    def _compute_obligation_financial_impact(self) -> Dict[str, Any]:
        """Compute financial impact of contract obligations."""
        try:
            obligations = self.contract.obligations.all()
        except Exception:
            obligations = []

        total_annual_impact = 0
        obligation_count = len(obligations)
        frequency_breakdown = {"ONE_TIME": 0, "MONTHLY": 0, "QUARTERLY": 0, "ANNUAL": 0, "EVENT_BASED": 0}

        for obs in obligations:
            freq = obs.frequency or "ONE_TIME"
            frequency_breakdown[freq] = frequency_breakdown.get(freq, 0) + 1

            # Estimate financial impact based on frequency
            if freq == "ANNUAL":
                # Would need amount - for now use placeholder
                total_annual_impact += 1000  # Placeholder
            elif freq == "MONTHLY":
                total_annual_impact += 100  # Placeholder monthly * 12
            elif freq == "QUARTERLY":
                total_annual_impact += 300  # Placeholder quarterly * 4
            elif freq == "ONE_TIME":
                total_annual_impact += 500  # Placeholder one-time
            # EVENT_BASED has no regular annual impact

        return {
            "obligation_count": obligation_count,
            "frequency_breakdown": frequency_breakdown,
            "estimated_annual_financial_impact": round(total_annual_impact, 2),
            "details": [
                {
                    "description": o.description[:80] if o.description else "",
                    "frequency": o.frequency,
                    "due_date": str(o.due_date) if o.due_date else "",
                    "completion_status": o.completion_status,
                }
                for o in obligations[:5]
            ]
        }

    def _compute_sla_financial_potential(self) -> Dict[str, Any]:
        """Compute financial potential from SLA penalties/compliance."""
        try:
            slas = self.contract.slas.all()
        except Exception:
            slas = []

        total_potential = 0
        sla_details = []

        for sla in slas:
            metric = sla.metric.lower() if sla.metric else ""
            target = sla.target_value or ""

            # Estimate financial impact based on SLA metric
            if "availability" in metric or "uptime" in metric:
                # Poor SLA compliance could mean penalties
                total_potential += 2000  # Placeholder annual penalty amount
            elif "response time" in metric or "throughput" in metric:
                total_potential += 1000  # Placeholder
            elif "precision" in metric or "accuracy" in metric:
                total_potential += 500  # Placeholder

            sla_details.append({
                "metric": sla.metric,
                "target_value": sla.target_value,
                "is_primary": sla.is_primary,
                "potential_financial_impact": "Estimated",
            })

        return {
            "sla_count": len(slas),
            "total_potential_financial_impact": round(total_potential, 2),
            "sla_details": sla_details,
        }

    def _get_comparative_contracts(self, limit: int = 5) -> List[Dict[str, Any]]:
        """Get comparable contracts for benchmarking."""
        try:
            # Get contracts from same tenant, same type, same counterparty
            queryset = Contract.objects.filter(tenant=self.tenant)

            # Filter by counterparty if available
            if self.contract.counterparty:
                queryset = queryset.filter(counterparty__icontains=self.contract.counterparty)

            # Exclude self and limit
            comparable = queryset.exclude(pk=self.contract.pk)[:limit]

            results = []
            for c in comparable:
                c_metrics = ContractFinancialMetrics(c)
                c_data = {
                    "contract_number": c.contract_number,
                    "title": c.title,
                    "counterparty": c.counterparty or "",
                    "value": float(c.contract_value) if c.contract_value else 0,
                    "currency": c.currency,
                    "status": c.status,
                    "financial_risk_score": c_metrics.compute_metrics()["financial_risk_score"]["score"],
                }
                results.append(c_data)
            return results
        except Exception as e:
            logger.error(f"Comparative analysis error: {e}")
            return []

    def _get_comparative_analysis(self) -> Dict[str, Any]:
        """Get comparative financial analysis."""
        comparable = self._get_comparative_contracts()

        if not comparable:
            return {
                "comparable_contracts": [],
                "benchmark": {
                    "avg_value": 0,
                    "median_value": 0,
                    "risk_score_range": [0, 0],
                    "note": "No comparable contracts found",
                },
            }

        values = [c["value"] for c in comparable if c["value"] > 0]
        risk_scores = [c["financial_risk_score"] for c in comparable]

        return {
            "comparable_contracts": comparable,
            "benchmark": {
                "avg_value": round(sum(values) / len(values), 2) if values else 0,
                "median_value": round(sorted(values)[len(values) // 2], 2) if values else 0,
                "avg_risk_score": round(sum(risk_scores) / len(risk_scores), 2) if risk_scores else 0,
                "risk_score_range": [min(risk_scores), max(risk_scores)] if risk_scores else [0, 0],
                "note": "Benchmarks based on similar contracts in the tenant",
            },
        }

# â”€â”€ Contract-Invoice Integration â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

class ContractInvoiceIntegration:
    """Handles integration between contracts and the invoice/payable system."""

    def __init__(self, contract: Contract):
        self.contract = contract

    def find_associated_invoices(self) -> List[Dict[str, Any]]:
        """Find invoices associated with this contract."""
        try:
            # Search invoices by counterparty matching
            counterparty = self.contract.counterparty or ""
            if not counterparty:
                return []

            # Find invoices from same vendor/counterparty
            invoices = Invoice.objects.filter(
                tenant=self.contract.tenant,
                vendor__name__icontains=counterparty,
            )[:20]

            result = []
            for inv in invoices:
                result.append({
                    "invoice_id": str(inv.id),
                    "invoice_number": inv.invoice_number,
                    "amount": float(inv.amount) if inv.amount else 0,
                    "status": inv.status,
                    "currency": inv.currency,
                    "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else "",
                    "due_date": inv.due_date.isoformat() if inv.due_date else "",
                    "is_paid": inv.is_paid,
                })

            return result
        except Exception as e:
            logger.error(f"Invoice integration error: {e}")
            return []

    def compute_unpaid_contract_amount(self) -> Dict[str, Any]:
        """Compute unpaid amount based on associated invoices."""
        invoices = self.find_associated_invoices()

        total_invoice_amount = sum(i["amount"] for i in invoices)
        total_paid = sum(i["amount"] for i in invoices if i["is_paid"])
        total_unpaid = total_invoice_amount - total_paid

        # Also get contract value for comparison
        contract_value = self._get_contract_value() or 0

        return {
            "contract_value": contract_value,
            "total_invoice_amount": round(total_invoice_amount, 2),
            "total_paid": round(total_paid, 2),
            "total_unpaid": round(total_unpaid, 2),
            "unpaid_percentage": round((total_unpaid / max(contract_value, 1)) * 100, 2),
            "invoice_count": len(invoices),
            "invoices": invoices,
        }

    def get_outstanding_obligations_by_date(self) -> Dict[str, Any]:
        """Get obligations grouped by due date proximity."""
        try:
            obligations = self.contract.obligations.all()
        except Exception:
            obligations = []

        from django.utils import timezone

        now = timezone.now().date()
        grouped = {
            "overdue": [],
            "due_soon": [],  # Within 30 days
            "upcoming": [],  # After 30 days
            "completed": [],
        }

        for obs in obligations:
            due_date = obs.due_date
            if not due_date:
                grouped["completed"].append({
                    "description": obs.description[:60] if obs.description else "",
                    "frequency": obs.frequency,
                })
                continue

            days_until_due = (due_date - now).days

            if days_until_due < 0:
                grouped["overdue"].append({
                    "description": obs.description[:60] if obs.description else "",
                    "frequency": obs.frequency,
                    "due_date": str(due_date),
                    "days_overdue": abs(days_until_due),
                })
            elif days_until_due <= 30:
                grouped["due_soon"].append({
                    "description": obs.description[:60] if obs.description else "",
                    "frequency": obs.frequency,
                    "due_date": str(due_date),
                    "days_until_due": days_until_due,
                })
            else:
                grouped["upcoming"].append({
                    "description": obs.description[:60] if obs.description else "",
                    "frequency": obs.frequency,
                    "due_date": str(due_date),
                    "days_until_due": days_until_due,
                })

        return {
            "grouped": grouped,
            "overdue_count": len(grouped["overdue"]),
            "due_soon_count": len(grouped["due_soon"]),
            "upcoming_count": len(grouped["upcoming"]),
            "completed_count": len(grouped["completed"]),
        }

# â”€â”€ Contract-Payment Batch Integration â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

class ContractPaymentBatchIntegration:
    """Handles integration between contracts and payment batch scheduling."""

    def __init__(self, contract: Contract):
        self.contract = contract

    def can_schedule_payment(self) -> Dict[str, Any]:
        """Check if a payment can be scheduled for this contract."""
        # A payment can be scheduled if:
        # 1. Contract has a value
        # 2. Contract is in a status that allows payments
        # 3. Associated invoices exist and are unpaid

        has_value = self.contract.contract_value is not None
        allowed_statuses = ["APPROVED", "ANALYSIS_COMPLETE", "EXECUTED"]
        allowed = self.contract.status in allowed_statuses

        # Check invoices
        invoices_integration = ContractInvoiceIntegration(self.contract)
        invoices = invoices_integration.find_associated_invoices()
        unpaid_invoices = [i for i in invoices if not i["is_paid"]]

        return {
            "can_schedule": has_value and allowed and len(unpaid_invoices) > 0,
            "contract_status": self.contract.status,
            "contract_value": self._get_contract_value(),
            "unpaid_invoice_count": len(unpaid_invoices),
            "total_unpaid_invoices": round(sum(i["amount"] for i in unpaid_invoices), 2),
            "suggested_payment_amount": round(sum(i["amount"] for i in unpaid_invoices), 2) if unpaid_invoices else self._get_contract_value(),
        }

    def get_payment_schedule_recommendations(self) -> Dict[str, Any]:
        """Get payment schedule recommendations based on contract terms."""
        terms_analysis = self.contract.payment_terms or ""
        cash_flow = self._compute_cash_flow_impact()
        value = self._get_contract_value() or 0

        # Determine payment schedule based on terms
        if "net 30" in terms_analysis.get("terms_raw", "").lower():
            schedule_type = "Monthly in arrears"
            schedule_frequency = "monthly"
        elif "net 60" in terms_analysis.get("terms_raw", "").lower():
            schedule_type = "Bi-monthly"
            schedule_frequency = "every 2 months"
        elif "net 90" in terms_analysis.get("terms_raw", "").lower():
            schedule_type = "Quarterly"
            schedule_frequency = "quarterly"
        elif any(kw in terms_analysis.get("terms_raw", "").lower() for kw in ["monthly", "monthly in arrears"]):
            schedule_type = "Monthly in arrears"
            schedule_frequency = "monthly"
        else:
            schedule_type = "Per contract terms"
            schedule_frequency = "as agreed"

        # Get associated unpaid invoices for scheduling
        invoices_integration = ContractInvoiceIntegration(self.contract)
        invoices = invoices_integration.find_associated_invoices()
        unpaid = [i for i in invoices if not i["is_paid"]]

        total_unpaid = sum(i["amount"] for i in unpaid)

        return {
            "schedule_type": schedule_type,
            "frequency": schedule_frequency,
            "total_contract_value": value,
            "total_unpaid_invoices": round(total_unpaid, 2),
            "invoice_count": len(unpaid),
            "recommended_payment_schedule": schedule_frequency,
            "cash_flow_timing": cash_flow.get("payment_timing", "Unknown"),
        }
