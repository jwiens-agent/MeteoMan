"""Source registry: which adapter plays which role (PLAN §1, T18).

``SourceRegistry.from_settings`` builds the real adapters, or the fakes of
:mod:`meteoman.sources.fake` when ``METEOMAN_FAKE_SOURCES=1`` (tests and demo mode).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from meteoman.core.cache import RawCache
from meteoman.core.config import Settings
from meteoman.sources.base import SourceAdapter
from meteoman.stations.catalog import Catalog

__all__ = ["SourceRegistry"]


def _no_check() -> None:
    return None


@dataclass
class SourceRegistry:
    """The adapters the pipeline uses.

    ``station`` supplies raw reports in station mode; ``reanalysis`` supplies ERA5 (gap fill
    and reanalysis mode); ``solar`` supplies POWER; ``solar_fallback`` supplies solar when
    ``solar`` cannot (ERA5, normally the same object as ``reanalysis``).
    ``reanalysis_ready`` raises ``CredentialsMissing`` when the reanalysis source cannot be
    used (no CDS key); it makes no network call, so the pipeline can fail early (D11).
    ``catalog`` loads the station catalog on demand.
    """

    station: SourceAdapter
    reanalysis: SourceAdapter
    solar: SourceAdapter
    solar_fallback: SourceAdapter
    reanalysis_ready: Callable[[], None] = field(default=_no_check)
    catalog: Callable[[], Catalog] | None = None

    def require_reanalysis(self) -> None:
        """Raise ``CredentialsMissing`` now if the reanalysis source cannot be used."""
        self.reanalysis_ready()

    @classmethod
    def fakes(cls, **kwargs: object) -> SourceRegistry:
        """Registry of fixture/synthetic adapters; ``kwargs`` override ``station``, ``solar``…"""
        from meteoman.sources.fake import (
            FakeReanalysisAdapter,
            FakeSolarAdapter,
            FakeStationAdapter,
            fake_catalog,
        )

        station = kwargs.pop("station", None) or FakeStationAdapter()
        reanalysis = kwargs.pop("reanalysis", None) or FakeReanalysisAdapter()
        solar = kwargs.pop("solar", None) or FakeSolarAdapter()
        fallback = kwargs.pop("solar_fallback", None) or reanalysis
        ready = kwargs.pop("reanalysis_ready", None)
        if ready is None:
            ready = getattr(reanalysis, "check_credentials", _no_check)
        catalog = kwargs.pop("catalog", None) or fake_catalog
        if kwargs:
            raise TypeError(f"unexpected arguments: {sorted(kwargs)}")
        return cls(
            station=station,  # type: ignore[arg-type]
            reanalysis=reanalysis,  # type: ignore[arg-type]
            solar=solar,  # type: ignore[arg-type]
            solar_fallback=fallback,  # type: ignore[arg-type]
            reanalysis_ready=ready,  # type: ignore[arg-type]
            catalog=catalog,  # type: ignore[arg-type]
        )

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
        cds_client: object | None = None,
    ) -> SourceRegistry:
        """Real adapters on the raw cache of ``settings``, or fakes when ``fake_sources``.

        ``client`` and ``cds_client`` are injection points for tests (an ``httpx.Client`` with a
        mock transport, a ``CdsClient``). The CDS key itself is read from the environment by
        the ERA5 adapter, never stored here.
        """
        if settings.fake_sources:
            return cls.fakes()
        from meteoman.sources.era5 import Era5Adapter, check_credentials
        from meteoman.sources.ghcnh import GhcnhAdapter
        from meteoman.sources.power import PowerAdapter

        settings.ensure_dirs()
        cache = RawCache(settings.cache_dir)
        era5 = Era5Adapter(client=cds_client, cache=cache)  # type: ignore[arg-type]
        return cls(
            station=GhcnhAdapter(client=client, cache=cache),
            reanalysis=era5,
            solar=PowerAdapter(client=client, cache=cache),
            solar_fallback=era5,
            reanalysis_ready=check_credentials,
            catalog=lambda: Catalog.load(cache, client),
        )
