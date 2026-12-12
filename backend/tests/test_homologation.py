import json
from datetime import date
from struct import pack
from urllib.error import URLError

import pytest
from pydantic import ValidationError

from eifounder.founder.audio import MAX_CLIP_FRAMES, MAX_WAV_BYTES, validate_wav_pcm
from eifounder.release import pilot
from eifounder.research.retrieval import RetrievalBatch, RetrievalLimits, RetrievedSource, Rights


def pcm(frames):
    size = frames * 2
    return pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        size + 36,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        16000,
        32000,
        2,
        16,
        b"data",
        size,
    ) + bytes(size)


def test_voice_contract_bounds_real_bytes_and_duration():
    short = pcm(1)
    maximum = pcm(MAX_CLIP_FRAMES)
    assert validate_wav_pcm(short).duration_ms_ceiling == 1
    assert len(maximum) == MAX_WAV_BYTES == 480044
    assert validate_wav_pcm(maximum).duration_ms_ceiling == 15000
    with pytest.raises(ValueError, match="audio_size"):
        validate_wav_pcm(pcm(MAX_CLIP_FRAMES + 1))
    for bad in (
        short[0:44],
        short[:-1],
        short + b"\x00\x00",
        short[:22] + b"\x02\x00" + short[24:],
    ):
        with pytest.raises(ValueError):
            validate_wav_pcm(bad)
    for offset in (4, 16, 20, 24, 28, 32, 34, 36, 40):
        damaged = bytearray(short)
        damaged[offset] ^= 0x80
        with pytest.raises(ValueError):
            validate_wav_pcm(damaged)


def test_retrieval_requires_independent_source_rights_and_holds_unknown_cost():
    today = date(2026, 12, 12)
    limits = RetrievalLimits(
        queries=1,
        results=2,
        received_bytes=400,
        timeout_ms=1000,
        ceiling_microusd=12000,
    )
    hit = RetrievedSource(
        url="https://example.com/methods",
        discovery_provider="fixture",
        consulted_on=today,
        method="discovery_only",
    )
    assert not hit.permits_evidence(today)
    with pytest.raises(ValidationError):
        RetrievedSource.model_validate(hit.model_dump() | {"excerpt": "Prohibited snippet"})
    grant = Rights(
        basis="https://example.com/terms",
        checked_on=today,
        retain_metadata="granted",
        retain_excerpt="granted",
        export_evidence="granted",
        retention="through_date",
        retain_until=date(2027, 1, 1),
    )
    source = RetrievedSource(
        url=hit.url,
        consulted_on=today,
        method="authorized_source",
        source_rights=grant,
        excerpt="Trecho de dados abertos de teste, sem valor de mercado.",
    )
    assert source.permits_evidence(today, date(2026, 12, 31))
    assert not source.permits_evidence(today)
    assert not source.permits_evidence(today, date(2027, 2, 1))
    withheld = grant.model_copy(update={"export_evidence": "prohibited"})
    assert not source.model_copy(update={"source_rights": withheld}).permits_evidence(
        today, date(2026, 12, 31)
    )
    result = RetrievalBatch(
        queries=1,
        received_bytes=100,
        elapsed_ms=500,
        reserved_microusd=12000,
        results=[hit, source],
    )
    result.verify_limits(limits)
    assert result.accounted_microusd == 12000
    for update in (
        {"queries": 2},
        {"received_bytes": 401},
        {"elapsed_ms": 1001},
        {"reserved_microusd": 11999},
        {"billed_microusd": 12001},
    ):
        with pytest.raises(ValueError, match="retrieval_limit"):
            result.model_copy(update=update).verify_limits(limits)


def test_keyless_transport_probe_and_dated_cost_reference(monkeypatch):
    calls = []

    class OfflineProxy:
        def open(self, request, *, timeout):
            calls.append((request.get_full_url(), request.get_method()))
            assert not request.has_header("Authorization")
            assert timeout == 6
            raise URLError("Tunnel connection failed: 403 Forbidden")

    monkeypatch.setattr(pilot, "build_opener", lambda *_args: OfflineProxy())
    report = pilot.diagnostic(probe=True)
    assert calls == [(pilot.MODELS_ENDPOINT, "GET")]
    assert report["network"]["status"] == "proxy_denied"
    assert report["reference_profile"]["worst_case_usd"] == pilot.Decimal("0.026")
    assert report["reference_profile"]["proposed_cap_usd"] == pilot.Decimal("0.10")
    assert "authorization" in json.dumps(report, default=str)
