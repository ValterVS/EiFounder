"""Read-only local preflight for one time-limited staging turn on a fictional business."""

import argparse
import json
from datetime import timedelta

from ..config import settings
from ..founder.engine import text_selection
from ..security import now


def pilot_active() -> bool:
    return bool(
        settings.release_environment == "staging"
        and settings.founder_pilot_instance
        and settings.founder_pilot_business_id
        and settings.founder_pilot_request_id
        and settings.founder_pilot_max_microusd > 0
        and settings.founder_pilot_expires_at is not None
        and now() < settings.founder_pilot_expires_at <= now() + timedelta(hours=1)
    )


def diagnostic() -> dict:
    selected = text_selection(settings)
    cap = settings.founder_pilot_max_microusd
    worst = (
        settings.founder_context_limit * settings.founder_input_price_microusd_per_million
        + settings.founder_output_tokens * settings.founder_output_price_microusd_per_million
        + 999999
    ) // 1000000
    return {
        "instance": settings.founder_pilot_instance or None,
        "environment": settings.release_environment,
        "endpoint": "https://api.openai.com/v1/responses",
        "network": "not_probed",
        "credential_configured": bool(
            settings.openai_api_key and settings.openai_api_key.get_secret_value()
        ),
        "model": settings.founder_text_model,
        "provider_configured": bool(selected and selected.mode == "openai"),
        "price_date": settings.founder_price_date,
        "input_price_microusd_per_million": settings.founder_input_price_microusd_per_million,
        "output_price_microusd_per_million": settings.founder_output_price_microusd_per_million,
        "input_limit": settings.founder_context_limit,
        "output_limit": settings.founder_output_tokens,
        "timeout_seconds": settings.founder_timeout_seconds,
        "concurrency": [
            settings.founder_global_concurrency,
            settings.founder_account_concurrency,
            settings.founder_business_concurrency,
        ],
        "daily_caps_microusd": [
            settings.founder_global_daily_budget_microusd,
            settings.founder_account_daily_budget_microusd,
            settings.founder_business_daily_budget_microusd,
        ],
        "authorization_window_ready": pilot_active(),
        "authorized_cap_microusd": cap,
        "worst_case_microusd": worst,
        "worst_case_fits_authorization": 0 < worst <= cap,
    }


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(diagnostic(), indent=2, default=str))


if __name__ == "__main__":
    main()
