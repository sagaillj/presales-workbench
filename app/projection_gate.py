"""Allow useful local projections while keeping completion failures explicit."""
from copy import deepcopy


def obligation_assessment(gaps, require_full_historical=False):
    """Retain named historical unknowns independently from current capture."""
    historical = [x for x in gaps if x.get('kind') == 'independent_historical_window'
                  and x.get('assessment_version') == 1
                  and x.get('scope') == 'historical_contact_only'
                  and x.get('current_action_capture_failure') is False]
    current = [x for x in gaps if x not in historical]
    return {'current_gaps': deepcopy(current), 'historical_residuals': deepcopy(historical),
            'blocking_gaps': deepcopy(gaps if require_full_historical else current),
            'full_historical_intake_verified': not bool(gaps)}


def projection_gate(gaps, save_partial=False, require_full_historical=False):
    assessment = obligation_assessment(gaps, require_full_historical)
    blocking = assessment['blocking_gaps']
    if blocking and not save_partial:
        raise ValueError('Uncovered customer commitments: ' + str(blocking))
    return {
        'state': 'partial' if blocking else 'capture_checks_passed',
        'completion_eligible': not bool(blocking),
        'gaps': deepcopy(blocking),
        'assessment': assessment,
        'historical_residuals': assessment['historical_residuals'],
        'full_source_coverage_claimed': False,
    }
