"""Read-only first-setup model guidance. No model-setting or scheduler transport."""

MODEL_ID = 'gpt-6.1-sol'
REASONING = 'high'
MODEL_PRELUDE = "For the first long setup, select GPT-6.1 Sol in Codex's model picker and set reasoning to High (model ID: gpt-6.1-sol).\n\nBefore the long setup, verify the active model and reasoning from trusted runtime metadata when available. If the model or reasoning differs, or cannot be verified, ask me once to select or confirm GPT-6.1 Sol with High reasoning. You may combine that confirmation with the initial bounded-source consent, and reuse a confirmation already given in this chat. This prompt cannot change the active model. Do not edit global Codex model settings or change existing daily-job models, cadence, consent or source permissions."


def recommendation():
    return {'model_id': MODEL_ID, 'model_label': 'GPT-6.1 Sol',
            'reasoning_effort': REASONING, 'reasoning_label': 'High',
            'scope': 'first_long_setup_only', 'verification': 'not_checked',
            'instructions': MODEL_PRELUDE,
            'changes_model': False, 'changes_existing_jobs': False}
