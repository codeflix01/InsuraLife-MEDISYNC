"""CareBarrier AI & CareTwin Healthcare Pathway Comparison Engine.

Deterministic, Decimal-safe constraint-based simulator comparing clinically appropriate
healthcare pathways for rural patients.
- Medical urgency ALWAYS overrides cost savings (never recommends delaying urgent care).
- Prevents double-counting overlapping insurance and government scheme benefits.
- Explicitly distinguishes verified/reference data, user-entered values, estimates, and unavailable data.
"""
from __future__ import annotations
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from healthcare_directory import search_facilities


def _rs(val: Decimal | float | int) -> int:
    return int(Decimal(str(val)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def identify_care_barriers(
    *,
    household_budget: int,
    estimated_episode_cost: int,
    transport_cost: int,
    nearest_distance_km: float | None,
    has_active_insurance: bool,
    scheme_likely_eligible: bool,
    preferred_language: str = "en",
    document_status: str = "NO_REPORT",
) -> list[dict[str, Any]]:
    """CareBarrier AI: Deterministic accessibility, financial, distance, and trust barrier identification."""
    barriers: list[dict[str, Any]] = []

    if estimated_episode_cost > household_budget and not scheme_likely_eligible and not has_active_insurance:
        barriers.append({
            "code": "FINANCIAL_AFFORDABILITY_BARRIER",
            "title": "High Out-of-Pocket Cost Relative to Household Budget",
            "severity": "HIGH",
            "evidence": f"Estimated cost ₹{estimated_episode_cost:,} exceeds declared budget ₹{household_budget:,} with no active cover.",
            "mitigation": "Prioritize public PHC/CHC care, verify PM-JAY/state scheme eligibility, and request Jan Aushadhi generics.",
        })
    elif estimated_episode_cost > household_budget:
        barriers.append({
            "code": "BUDGET_STRAIN_RISK",
            "title": "Potential Budget Strain Without Coverage Offset",
            "severity": "MEDIUM",
            "evidence": f"Gross episode estimate ₹{estimated_episode_cost:,} exceeds ₹{household_budget:,} budget prior to offsets.",
            "mitigation": "Confirm scheme empanelment or cashless pre-authorization before admission.",
        })

    if nearest_distance_km is not None and nearest_distance_km > 15.0:
        barriers.append({
            "code": "GEOGRAPHIC_DISTANCE_BARRIER",
            "title": "Long Travel Distance to Referral Facility",
            "severity": "HIGH" if nearest_distance_km > 30.0 else "MEDIUM",
            "evidence": f"Nearest matching referral facility is ~{nearest_distance_km} km away.",
            "mitigation": "Use village Sub-Centre/PHC for stabilization or call 108/102 free ambulance if urgent.",
        })

    if household_budget > 0 and transport_cost > max(500, int(household_budget * 0.15)):
        barriers.append({
            "code": "TRANSPORT_EXPENSE_BARRIER",
            "title": "Significant Transport Cost Burden",
            "severity": "MEDIUM",
            "evidence": f"Estimated travel expense ₹{transport_cost:,} consumes >15% of episode budget.",
            "mitigation": "Check JSSK free transport (102) for maternal/infant care or 108 in emergencies.",
        })

    if not has_active_insurance:
        barriers.append({
            "code": "INSURANCE_COVERAGE_GAP",
            "title": "No Active Private Health Policy Linked",
            "severity": "LOW" if scheme_likely_eligible else "MEDIUM",
            "evidence": "Account currently has NO_POLICY status.",
            "mitigation": "Verify PM-JAY / state scheme eligibility first; explore base + super-top-up options in InsuraFinance.",
        })

    if preferred_language in {"hi", "mr", "ta"}:
        barriers.append({
            "code": "LANGUAGE_COMPREHENSION_BARRIER",
            "title": "Regional Language Medical Navigation Needed",
            "severity": "LOW",
            "evidence": f"Patient prefers regional language ({preferred_language.upper()}) over English clinical jargon.",
            "mitigation": "Use VoiceBack AI teach-back and multilingual Report Explainer before consultation.",
        })

    if document_status in {"SOURCE_UNVERIFIED", "CONTENT_RECOGNIZED_AUTHENTICITY_PENDING"}:
        barriers.append({
            "code": "DOCUMENT_PROVENANCE_PENDING",
            "title": "Independent Lab Authentication Pending",
            "severity": "LOW",
            "evidence": "Report passed local offline extraction, but lab issuer verification is unavailable.",
            "mitigation": "Carry original paper/SMS lab report or QR Passport to the doctor.",
        })

    return barriers


def simulate_caretwin_pathways(
    *,
    estimated_treatment_cost: int = 15000,
    household_budget: int = 5000,
    transport_cost_override: int | None = None,
    has_active_insurance: bool = False,
    insurance_sum_insured: int = 0,
    insurance_deductible: int = 0,
    insurance_copay_pct: int = 0,
    scheme_likely_eligible: bool = True,
    scheme_name: str = "PM-JAY / State Health Scheme",
    urgency_level: str = "ROUTINE_PHC",
    is_emergency: bool = False,
    state: str = "",
    lat: float | None = None,
    lng: float | None = None,
    demo_mode: bool = False,
    facilities_api_url: str = "",
    facilities_api_key: str = "",
    insuramap_facilities: list[dict] | None = None,
    insuramap_status: str = "",
) -> dict[str, Any]:
    """Compare clinically appropriate healthcare pathways side-by-side using deterministic math."""
    urg = (urgency_level or "ROUTINE_PHC").upper()
    urgent_override = bool(is_emergency or urg == "EMERGENCY_IMMEDIATE")
    urgent_today = urgent_override or urg == "URGENT_TODAY"

    facilities = list(insuramap_facilities or [])
    if not facilities:
        facilities = search_facilities(
            state=state, lat=lat, lng=lng, demo_mode=demo_mode, facilities_api_url=facilities_api_url, facilities_api_key=facilities_api_key
        ) or search_facilities(lat=lat, lng=lng, demo_mode=demo_mode, facilities_api_url=facilities_api_url, facilities_api_key=facilities_api_key)
    phc_fac = next((f for f in facilities if f.get("facility_type") == "PHC" or f.get("category") == "phc"), facilities[0] if facilities else None)
    chc_fac = next((f for f in facilities if f.get("facility_type") in {"CHC", "DISTRICT_HOSPITAL"} or f.get("category") in {"government_hospital", "chc", "emergency"}), facilities[0] if facilities else None)

    def _dist_and_time(fac: dict | None) -> tuple[float | None, int | None, str]:
        if fac and fac.get("distance_km") is not None:
            d = float(fac["distance_km"])
            if fac.get("travel_duration_min") is not None:
                return d, int(fac["travel_duration_min"]), str(fac.get("distance_source") or "GOOGLE_ROUTES_API")
            mins = max(10, int(round((d / 30.0) * 60)))  # ~30 km/h rural road average
            return d, mins, str(fac.get("distance_source") or "GPS_HAVERSINE_ESTIMATE")
        return None, None, "UNAVAILABLE_LOCATION_NOT_SHARED"

    phc_dist, phc_mins, phc_dist_src = _dist_and_time(phc_fac)
    chc_dist, chc_mins, chc_dist_src = _dist_and_time(chc_fac)

    base_tx = max(500, int(estimated_treatment_cost))
    transport_source_status = (
        "USER_ENTERED"
        if transport_cost_override is not None
        else ("GPS_ESTIMATE" if chc_dist is not None else "UNAVAILABLE_ENTER_LOCAL_COST")
    )
    base_transport = (
        max(0, int(transport_cost_override))
        if transport_cost_override is not None
        else (max(100, int(round(chc_dist * 25))) if chc_dist is not None else 0)
    )

    def _calc_private_insurance(bill: int) -> int:
        if not has_active_insurance or insurance_sum_insured <= 0:
            return 0
        after_ded = max(0, bill - max(0, insurance_deductible))
        eligible = int(round(after_ded * (100 - min(80, max(0, insurance_copay_pct))) / 100.0))
        return min(insurance_sum_insured, eligible)

    pathways: list[dict[str, Any]] = []

    # 1. Government PHC / Ayushman Arogya Mandir
    phc_tx = 0 if not urgent_override else 200  # Public OPD/basic labs typically nominal/free
    phc_transport = 0 if urgent_override else max(50, int(round(base_transport * 0.4)))
    phc_oop = phc_tx + phc_transport
    pathways.append({
        "id": "GOVT_PHC",
        "name": "Government Primary Health Centre (PHC)",
        "facility_example": phc_fac["name"] if phc_fac else "Nearest Block PHC",
        "clinically_appropriate": not urgent_override,
        "appropriateness_note": (
            "Stabilization only in emergencies; proceed immediately to CHC/District Hospital via 108."
            if urgent_override
            else "Appropriate first-contact care for mild/moderate symptoms, fever, NCD & maternal checkups."
        ),
        "estimated_treatment_cost": phc_tx,
        "estimated_transport_cost": phc_transport,
        "transport_source_status": transport_source_status,
        "travel_distance_km": phc_dist,
        "estimated_travel_minutes": phc_mins,
        "distance_source": phc_dist_src,
        "potential_insurance_coverage": 0,
        "potential_scheme_assistance": 0,
        "benefit_overlap_rule": "Public subsidized facility — no private/PM-JAY claim overlap.",
        "total_estimated_oop": phc_oop,
        "funding_gap": max(0, phc_oop - household_budget),
        "within_budget": phc_oop <= household_budget,
        "data_source_status": "USER_PARAMETERIZED_AND_PUBLIC_IPHS_REFERENCE",
        "advantages": ["Free/nominal OPD consultation & essential medicines", "Close to village/block"],
        "limitations": ["Limited specialist/surgical or ICU capability", "May refer to CHC/District Hospital if complex"],
    })

    # 2. Government CHC / District Hospital (Emergency & Specialist Public Care)
    chc_gross = max(1500, int(round(base_tx * 0.35)))  # Public subsidized cost baseline
    chc_scheme_cov = chc_gross if scheme_likely_eligible else int(round(chc_gross * 0.6))
    chc_transport = 0 if urgent_override else base_transport  # 108 emergency ambulance is free
    chc_oop = max(0, chc_gross - chc_scheme_cov) + chc_transport
    pathways.append({
        "id": "GOVT_CHC_DH",
        "name": "Government CHC / District Hospital (Public + Scheme)",
        "facility_example": chc_fac["name"] if chc_fac else "Nearest CHC / District Hospital",
        "clinically_appropriate": True,
        "appropriateness_note": (
            "TOP CLINICAL PRIORITY: Equipped for emergency stabilization, specialists, and 108 ambulance handover."
            if urgent_override
            else "Suitable for specialist OPD, diagnostics, maternal/pediatric admissions, and emergencies."
        ),
        "estimated_treatment_cost": chc_gross,
        "estimated_transport_cost": chc_transport,
        "travel_distance_km": chc_dist,
        "estimated_travel_minutes": chc_mins,
        "distance_source": chc_dist_src,
        "potential_insurance_coverage": 0,
        "potential_scheme_assistance": chc_scheme_cov,
        "benefit_overlap_rule": f"Public subsidy / {scheme_name} applied (private insurance not double-counted).",
        "total_estimated_oop": chc_oop,
        "funding_gap": max(0, chc_oop - household_budget),
        "within_budget": chc_oop <= household_budget,
        "data_source_status": "PUBLIC_REFERENCE_ESTIMATE",
        "advantages": ["Free 108 emergency ambulance & subsidized/cashless care", "Specialists, X-ray & inpatient beds"],
        "limitations": ["Longer travel distance & OPD wait times", "Confirm PM-JAY/state card at Ayushman Mitra desk"],
    })

    # 3. Scheme-Assisted Empanelled Private Hospital
    sch_gross = base_tx
    # Prevent double counting: if scheme eligible, use scheme cap (PM-JAY reference ₹5L for inpatient); else private insurance
    if scheme_likely_eligible:
        sch_cov = min(sch_gross, 500000)
        sch_ins = 0
        overlap_note = f"Indicative {scheme_name} inpatient cover applied (private insurance excluded to prevent double-counting)."
    else:
        sch_cov = 0
        sch_ins = _calc_private_insurance(sch_gross)
        overlap_note = "Scheme eligibility not indicated; private policy estimate applied instead."
    sch_oop = max(0, sch_gross - sch_cov - sch_ins) + base_transport
    pathways.append({
        "id": "SCHEME_EMPANELLED_PRIVATE",
        "name": "Scheme-Empanelled Hospital (PM-JAY / State Network)",
        "facility_example": "Empanelled CHC / Trust / Private Network Hospital",
        "clinically_appropriate": True,
        "appropriateness_note": "Appropriate for secondary/tertiary hospitalization if PM-JAY/state e-card and package eligibility are confirmed.",
        "estimated_treatment_cost": sch_gross,
        "estimated_transport_cost": base_transport,
        "travel_distance_km": chc_dist,
        "estimated_travel_minutes": chc_mins,
        "distance_source": chc_dist_src,
        "potential_insurance_coverage": sch_ins,
        "potential_scheme_assistance": sch_cov,
        "benefit_overlap_rule": overlap_note,
        "total_estimated_oop": sch_oop,
        "funding_gap": max(0, sch_oop - household_budget),
        "within_budget": sch_oop <= household_budget,
        "data_source_status": "ESTIMATED_HYPOTHETICAL_PENDING_PORTAL_CHECK",
        "advantages": ["Cashless package coverage when verified on beneficiary.nha.gov.in", "Shorter waiting times than DH"],
        "limitations": ["Pre-auth & package rules apply; OPD visits generally not covered by PM-JAY", "Must verify empanelment first"],
    })

    # 4. Private Healthcare Facility (Private Insurance or Self-Pay)
    priv_gross = int(round(base_tx * 1.25))
    priv_ins = _calc_private_insurance(priv_gross)
    priv_oop = max(0, priv_gross - priv_ins) + base_transport
    pathways.append({
        "id": "PRIVATE_FACILITY",
        "name": "Private Clinic / Private Hospital",
        "facility_example": "Local Private Nursing Home / Multi-Specialty Hospital",
        "clinically_appropriate": True,
        "appropriateness_note": "Fastest elective specialist access; verify TPA cashless network if using private insurance.",
        "estimated_treatment_cost": priv_gross,
        "estimated_transport_cost": base_transport,
        "travel_distance_km": chc_dist,
        "estimated_travel_minutes": chc_mins,
        "distance_source": chc_dist_src,
        "potential_insurance_coverage": priv_ins,
        "potential_scheme_assistance": 0,
        "benefit_overlap_rule": "Private insurance calculation only (deductible & co-pay applied; no govt scheme stacking).",
        "total_estimated_oop": priv_oop,
        "funding_gap": max(0, priv_oop - household_budget),
        "within_budget": priv_oop <= household_budget,
        "data_source_status": "ESTIMATED_USER_PARAMETERIZED",
        "advantages": ["Minimal OPD queue", "Specialist availability"],
        "limitations": ["Highest OOP cost without active insurance", "Non-payable consumables & room sublimits may apply"],
    })

    # 5. Teleconsultation (eSanjeevani / PHC Tele-OPD) — strictly blocked for emergencies!
    tele_cost = 0
    tele_oop = 0
    pathways.append({
        "id": "TELECONSULTATION",
        "name": "Teleconsultation (eSanjeevani / PHC Tele-OPD Reference)",
        "facility_example": "National Telemedicine Service (esanjeevani.mohfw.gov.in)",
        "clinically_appropriate": not urgent_today,
        "appropriateness_note": (
            "DISABLED FOR URGENT/EMERGENCY SYMPTOMS: In-person emergency or PHC/CHC physical examination is mandatory."
            if urgent_today
            else "Convenient zero-travel option for mild follow-ups, report reviews, and prescription renewals."
        ),
        "estimated_treatment_cost": tele_cost,
        "estimated_transport_cost": 0,
        "travel_distance_km": 0.0,
        "estimated_travel_minutes": 0,
        "distance_source": "REMOTE_TELEHEALTH",
        "potential_insurance_coverage": 0,
        "potential_scheme_assistance": 0,
        "benefit_overlap_rule": "Public digital consultation reference.",
        "total_estimated_oop": tele_oop,
        "funding_gap": 0,
        "within_budget": True,
        "data_source_status": "PUBLIC_REFERENCE",
        "advantages": ["Zero travel cost & time", "Free public doctor tele-OPD"],
        "limitations": ["Cannot perform physical exam, IV stabilization, or lab tests", "Requires stable smartphone connectivity"],
    })

    # Deterministic Constraint-Based Ranking:
    # Rule 1: Clinically appropriate pathways always outrank inappropriate ones.
    # Rule 2: If urgent_override is True, GOVT_CHC_DH (emergency-ready) is locked Rank #1 regardless of cost.
    # Rule 3: Otherwise rank by clinically appropriate -> within_budget -> lowest total_estimated_oop.
    def _sort_key(p: dict) -> tuple:
        if urgent_override:
            return (
                0 if p["clinically_appropriate"] else 1,
                0 if p["id"] == "GOVT_CHC_DH" else (1 if p["id"] == "SCHEME_EMPANELLED_PRIVATE" else 2),
                p["total_estimated_oop"],
            )
        return (
            0 if p["clinically_appropriate"] else 1,
            0 if p["within_budget"] else 1,
            p["total_estimated_oop"],
        )

    pathways.sort(key=_sort_key)
    for idx, p in enumerate(pathways, start=1):
        p["rank"] = idx
        p["recommended"] = idx == 1

    barriers = identify_care_barriers(
        household_budget=household_budget,
        estimated_episode_cost=base_tx,
        transport_cost=base_transport,
        nearest_distance_km=chc_dist,
        has_active_insurance=has_active_insurance,
        scheme_likely_eligible=scheme_likely_eligible,
    )

    return {
        "urgency_level": urg,
        "urgency_override_applied": urgent_override,
        "ranking_rationale": (
            "URGENCY OVERRIDE ACTIVE: Ranked emergency-capable CHC/District Hospital #1 regardless of cost; non-urgent teleconsultation disabled."
            if urgent_override
            else "Ranked by clinical appropriateness first, then household budget fit and lowest net out-of-pocket expenditure (without double-counting benefits)."
        ),
        "inputs": {
            "estimated_treatment_cost": base_tx,
            "household_budget": household_budget,
            "transport_cost": base_transport,
            "transport_source_status": transport_source_status,
            "has_active_insurance": has_active_insurance,
            "insurance_sum_insured": insurance_sum_insured,
            "scheme_likely_eligible": scheme_likely_eligible,
        },
        "care_barriers": barriers,
        "pathways": pathways,
        "insuramap_facilities_used": (insuramap_facilities or [])[:3],
        "insuramap_status": insuramap_status or ("LIVE_MAPS_ATTACHED" if insuramap_facilities else "UNCONFIGURED_OR_NOT_ATTACHED"),
        "capability_verification_note": (
            "Google Maps provides facility name, location, distance & route time only. Treatment tariffs, bed capacity, "
            "and PM-JAY/insurer cashless acceptance MUST be verified separately with the facility."
        ),
        "disclaimer": (
            "Pathway costs combine user-entered parameters, public facility reference assumptions, and synthetic/illustrative calculations. "
            "Verify exact hospital tariffs, PM-JAY eligibility, and insurer cashless terms directly before admission."
        ),
    }
