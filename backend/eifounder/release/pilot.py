"""Read-only preflight for one time-limited staging turn on a fictional business."""

import argparse
import json
from datetime import date, timedelta
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..config import settings
from ..founder.engine import OPENAI_BASE_URL, text_selection
from ..security import now
from ..usage import estimate

PILOT_QUESTION = (
    "A oficina fictícia deveria oferecer retirada agendada? Utilize uma premissa financeira "
    "existente, proponha uma hipótese testável e explique quais informações ainda precisam "
    "ser investigadas."
)
PILOT_INPUT_LIMIT = 16000
PILOT_OUTPUT_LIMIT = 2000
PILOT_CAP_MICROUSD = 100000
PILOT_REFERENCE = {
    "model": "gpt-6.1-terra",
    "price_date": date(2026, 12, 12),
    "input_price_microusd_per_million": 1000000,
    "output_price_microusd_per_million": 5000000,
}
MODELS_ENDPOINT = f"{OPENAI_BASE_URL}/models"


def concurrency_limits() -> tuple[int, int, int]:
    return (
        settings.founder_global_concurrency,
        settings.founder_account_concurrency,
        settings.founder_business_concurrency,
    )


def daily_caps() -> tuple[int, int, int]:
    return (
        settings.founder_global_daily_budget_microusd,
        settings.founder_account_daily_budget_microusd,
        settings.founder_business_daily_budget_microusd,
    )


def maximum_reservation() -> int | None:
    if not (
        settings.founder_price_date
        and settings.founder_price_model == settings.founder_text_model
        and settings.founder_input_price_microusd_per_million
        and settings.founder_output_price_microusd_per_million
    ):
        return None
    return estimate(
        settings.founder_context_limit,
        settings.founder_output_tokens,
        settings.founder_input_price_microusd_per_million,
        settings.founder_output_price_microusd_per_million,
    )


def authorization_window_active() -> bool:
    timestamp = now()
    expires_at = settings.founder_pilot_expires_at
    return bool(
        settings.release_environment == "staging"
        and settings.cookie_secure
        and settings.release_instance_id.strip()
        and settings.release_instance_id == settings.founder_pilot_instance
        and settings.founder_pilot_business_id
        and settings.founder_pilot_request_id
        and expires_at is not None
        and timestamp + timedelta(seconds=settings.founder_timeout_seconds)
        < expires_at
        <= timestamp + timedelta(hours=1)
    )


def pilot_active() -> bool:
    selected = text_selection(settings)
    reserve = maximum_reservation()
    return bool(
        authorization_window_active()
        and selected
        and selected.mode == "openai"
        and settings.founder_context_limit <= PILOT_INPUT_LIMIT
        and settings.founder_output_tokens <= PILOT_OUTPUT_LIMIT
        and concurrency_limits() == (1, 1, 1)
        and not settings.research_allow_external
        and not settings.founder_allow_external_voice
        and reserve is not None
        and 0 < reserve <= min(settings.founder_pilot_max_microusd, *daily_caps())
        and 0 < settings.founder_pilot_max_microusd <= PILOT_CAP_MICROUSD
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe_transport() -> dict:
    """Use the configured transport without an Authorization header or inference."""
    request = Request(MODELS_ENDPOINT, method="GET")
    try:
        with build_opener(NoRedirect()).open(request, timeout=6) as response:
            code = response.status
    except HTTPError as exc:
        code = exc.code
        exc.close()
    except (URLError, TimeoutError) as exc:
        reason = str(exc)
        status = "proxy_denied" if "Tunnel connection failed: 403" in reason else "unavailable"
        return {"status": status, "endpoint": MODELS_ENDPOINT}
    status = "reached" if code in {200, 401} else "unexpected_http_status"
    return {"status": status, "endpoint": MODELS_ENDPOINT, "http_status": code}


def diagnostic(*, probe: bool = False) -> dict:
    selected = text_selection(settings)
    cap = settings.founder_pilot_max_microusd
    worst = maximum_reservation()
    reference = estimate(
        PILOT_INPUT_LIMIT,
        PILOT_OUTPUT_LIMIT,
        PILOT_REFERENCE["input_price_microusd_per_million"],
        PILOT_REFERENCE["output_price_microusd_per_million"],
    )
    return {
        "instance": settings.release_instance_id or None,
        "authorized_instance": settings.founder_pilot_instance or None,
        "environment": settings.release_environment,
        "endpoint": f"{OPENAI_BASE_URL}/responses",
        "network": probe_transport() if probe else {"status": "not_probed"},
        "credential_configured": bool(
            settings.openai_api_key and settings.openai_api_key.get_secret_value().strip()
        ),
        "model": settings.founder_text_model,
        "provider_configured": bool(selected and selected.mode == "openai"),
        "price_model": settings.founder_price_model or None,
        "price_date": settings.founder_price_date,
        "input_price_microusd_per_million": settings.founder_input_price_microusd_per_million,
        "output_price_microusd_per_million": settings.founder_output_price_microusd_per_million,
        "input_limit": settings.founder_context_limit,
        "output_limit": settings.founder_output_tokens,
        "timeout_seconds": settings.founder_timeout_seconds,
        "concurrency": concurrency_limits(),
        "daily_caps_microusd": daily_caps(),
        "authorization_expires_at": settings.founder_pilot_expires_at,
        "authorization_window_ready": authorization_window_active(),
        "pilot_configured": pilot_active(),
        "authorized_cap_microusd": cap,
        "worst_case_microusd": worst,
        "worst_case_usd": Decimal(worst).scaleb(-6) if worst is not None else None,
        "worst_case_fits_authorization": worst is not None and 0 < worst <= cap,
        "reference_profile": {
            **PILOT_REFERENCE,
            "input_limit": PILOT_INPUT_LIMIT,
            "output_limit": PILOT_OUTPUT_LIMIT,
            "concurrency": 1,
            "worst_case_usd": Decimal(reference).scaleb(-6),
            "proposed_cap_usd": Decimal(PILOT_CAP_MICROUSD).scaleb(-6),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--probe", action="store_true", help="Make one keyless HTTPS GET to /models"
    )
    args = parser.parse_args()
    print(json.dumps(diagnostic(probe=args.probe), indent=2, default=str))


if __name__ == "__main__":
    main()
