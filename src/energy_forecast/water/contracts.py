"""Validated scenario and time-indexed forecasts shared by simulation and planning."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

Action = tuple[int, int]


def number(value: object, name: str, minimum: float = 0, *, positive: bool = False) -> float:
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or value < minimum
        or (positive and value == 0)
    ):
        raise ValueError(f"{name}: se requiere un número finito en el rango permitido")
    return value


def integer(value: object, name: str, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name}: se requiere un entero >= {minimum}")
    return value


def utc(value: str | datetime) -> datetime:
    ts = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(ts, datetime) or ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError("Timestamp sin zona horaria")
    return ts.astimezone(UTC)


@dataclass(frozen=True)
class Pump:
    id: str
    flow_m3h: float
    head_m: float
    efficiency: float

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Identificador vacío")
        for key in ("flow_m3h", "head_m", "efficiency"):
            number(getattr(self, key), key, positive=True)
        if self.efficiency > 1:
            raise ValueError("Rendimiento superior a uno")


@dataclass(frozen=True)
class GeneratorSettings:
    weekday_multiplier: float = 1.035
    weekend_multiplier: float = 0.89
    demand_ar: float = 0.88
    demand_innovation_m3h: float = 1.15
    demand_white_m3h: float = 0.65
    base_ar: float = 0.72
    base_innovation_kw: float = 0.35

    def __post_init__(self):
        for f in fields(self):
            number(getattr(self, f.name), f.name)
        if self.demand_ar >= 1 or self.base_ar >= 1:
            raise ValueError("El coeficiente autorregresivo debe ser menor que uno")


@dataclass(frozen=True)
class WaterScenario:
    schema_version: int = 1
    source: str = "synthetic"
    timezone: str = "America/Santiago"
    start: str = "2025-01-06T03:00:00Z"
    seed: int = 42
    generator: GeneratorSettings = GeneratorSettings()
    step_minutes: int = 15
    horizon_steps: int = 96
    pumps: tuple[Pump, Pump] = (Pump("P1", 40, 30, 0.70), Pump("P2", 40, 30, 0.62))
    density_kg_m3: float = 1000
    gravity_ms2: float = 9.81
    tank_m3: float = 120
    min_m3: float = 24
    max_m3: float = 108
    initial_m3: float = 66
    target_m3: float = 66
    terminal_tolerance_m3: float = 2
    capacity_kw: float = 36
    min_on_minutes: int = 30
    min_off_minutes: int = 15
    initial_off_minutes: int = 30
    initial_on: tuple = (0, 0)
    initial_age_minutes: tuple | None = None
    prior_starts_utc: tuple = ((), ())
    announced_intervals: tuple = ()
    fixed_actions_by_local_slot: tuple = ()
    starts_per_24h: int = 16
    start_penalty_usd: float = 0.01
    loss_m3h: float = 0
    solver_seconds: float = 5
    relative_gap: float = 0.001
    volume_tol_m3: float = 1e-6
    power_tol_kw: float = 1e-6
    binary_tol: float = 1e-6
    cost_tol_usd: float = 1e-6
    demand_m3h_by_hour: tuple = (20,) * 6 + (40,) * 6 + (50,) * 6 + (30,) * 6
    base_kw_by_hour: tuple = (18,) * 6 + (24,) * 6 + (26,) * 6 + (22,) * 6
    tariff_usd_kwh_by_hour: tuple = (0.08,) * 6 + (0.14,) * 11 + (0.30,) * 5 + (0.10,) * 2
    p1_level_band_m3: tuple = (48, 90)
    p2_level_band_m3: tuple = (36, 60)
    p1_cheap_band_m3: tuple = (80, 100)
    p1_other_band_m3: tuple = (48, 80)
    cheap_usd_kwh: float = 0.10

    def __post_init__(self):
        integer(self.schema_version, "schema_version")
        if self.schema_version != 1 or self.source != "synthetic":
            raise ValueError("Origen o versión de esquema desconocidos")
        utc(self.start)
        ZoneInfo(self.timezone)
        if len(self.initial_on) != 2 or any(
            type(v) is not int or v not in (0, 1) for v in self.initial_on
        ):
            raise ValueError("Estado inicial de bombas inválido")
        if self.initial_age_minutes is not None:
            if len(self.initial_age_minutes) != 2 or any(
                integer(v, "initial_age_minutes") % integer(self.step_minutes, "step_minutes")
                for v in self.initial_age_minutes
            ):
                raise ValueError("Duración inicial incoherente")
        if len(self.prior_starts_utc) != 2:
            raise ValueError("Se necesita una historia por bomba")
        for history in self.prior_starts_utc:
            times = tuple(utc(t) for t in history)
            if times != tuple(sorted(set(times))) or any(t >= utc(self.start) for t in times):
                raise ValueError("Historia inicial incoherente")
        if self.announced_intervals and (
            len(self.announced_intervals) != self.horizon_steps
            or any(
                r.time != utc(self.start) + k * self.step
                for k, r in enumerate(self.announced_intervals)
            )
        ):
            raise ValueError("Intervalos anunciados desalineados")
        if self.fixed_actions_by_local_slot and (
            len(self.fixed_actions_by_local_slot) * self.step_minutes != 1440
            or any(
                len(a) != 2 or any(type(v) is not int or v not in (0, 1) for v in a)
                for a in self.fixed_actions_by_local_slot
            )
        ):
            raise ValueError("Horario fijo incompatible con los intervalos locales")
        if len(self.pumps) != 2 or len({p.id for p in self.pumps}) != 2:
            raise ValueError("Se necesitan dos bombas con identificadores distintos")
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name in (
                "pumps",
                "schema_version",
                "timezone",
                "source",
                "start",
                "initial_on",
                "prior_starts_utc",
                "initial_age_minutes",
                "announced_intervals",
                "fixed_actions_by_local_slot",
                "generator",
            ):
                continue
            if f.name == "seed" or f.name == "starts_per_24h":
                integer(value, f.name, 0)
            elif f.name.endswith("minutes") or f.name == "horizon_steps":
                integer(value, f.name)
            elif isinstance(f.default, tuple):
                if len(value) != len(f.default):
                    raise ValueError(f"Longitud incorrecta de {f.name}")
                for item in value:
                    number(item, f.name)
                if f.name.endswith("band_m3") and value[0] >= value[1]:
                    raise ValueError(f"Banda incoherente: {f.name}")
            else:
                number(
                    value,
                    f.name,
                    positive=f.name
                    in {"tank_m3", "density_kg_m3", "gravity_ms2", "solver_seconds"},
                )
        if 1440 % self.step_minutes or any(
            v % self.step_minutes
            for v in (self.min_on_minutes, self.min_off_minutes, self.initial_off_minutes)
        ):
            raise ValueError("Duraciones incompatibles con el intervalo")
        if not (
            self.min_m3 < self.max_m3 <= self.tank_m3
            and self.min_m3 <= self.initial_m3 <= self.max_m3
        ):
            raise ValueError("Geometría o volumen inicial incoherente")
        if self.binary_tol >= 0.5:
            raise ValueError("Tolerancia binaria ambigua")

    @property
    def hours(self) -> float:
        return self.step_minutes / 60

    @property
    def step(self) -> timedelta:
        return timedelta(minutes=self.step_minutes)

    def powers(self) -> tuple[float, ...]:
        return tuple(
            self.density_kg_m3
            * self.gravity_ms2
            * p.flow_m3h
            * p.head_m
            / (3600 * 1000 * p.efficiency)
            for p in self.pumps
        )

    @classmethod
    def from_dict(cls, data: dict) -> WaterScenario:
        if not isinstance(data, dict):
            raise ValueError("El escenario debe ser un objeto JSON")
        values = dict(data)
        if "generator" in values:
            values["generator"] = GeneratorSettings(**values["generator"])
        if "fixed_actions_by_local_slot" in values:
            values["fixed_actions_by_local_slot"] = tuple(
                tuple(a) for a in values["fixed_actions_by_local_slot"]
            )
        if "announced_intervals" in values:
            values["announced_intervals"] = tuple(
                Interval(**r) for r in values["announced_intervals"]
            )
        if values.get("initial_age_minutes") is not None:
            values["initial_age_minutes"] = tuple(values["initial_age_minutes"])
        if "prior_starts_utc" in values:
            values["prior_starts_utc"] = tuple(tuple(h) for h in values["prior_starts_utc"])
        if "pumps" in values:
            values["pumps"] = tuple(Pump(**p) for p in values["pumps"])
        for f in fields(cls):
            if f.name in values and isinstance(f.default, tuple) and f.name != "pumps":
                values[f.name] = tuple(values[f.name])
        return cls(**values)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["announced_intervals"] = [
            dict(asdict(r), time=r.time.isoformat()) for r in self.announced_intervals
        ]
        return data


@dataclass(frozen=True)
class Interval:
    time: datetime
    demand_m3h: float
    base_kw: float
    price_usd_kwh: float
    capacity_kw: float
    loss_m3h: float
    available: tuple[bool, bool] = (True, True)

    def __post_init__(self):
        object.__setattr__(self, "time", utc(self.time))
        for key in ("demand_m3h", "base_kw", "price_usd_kwh", "capacity_kw", "loss_m3h"):
            number(getattr(self, key), key)
        if len(self.available) != 2 or any(type(a) is not bool for a in self.available):
            raise ValueError("Disponibilidad inválida")
        object.__setattr__(self, "available", tuple(self.available))


@dataclass(frozen=True)
class ObservedState:
    time: datetime
    volume_m3: float
    on: Action
    age_steps: tuple[int, int]
    starts: tuple[tuple[datetime, ...], tuple[datetime, ...]]
    quality: str = "good"

    @classmethod
    def initial(cls, c: WaterScenario, time: datetime | None = None) -> ObservedState:
        age = tuple(
            v // c.step_minutes for v in (c.initial_age_minutes or (c.initial_off_minutes,) * 2)
        )
        history = tuple(tuple(utc(t) for t in h) for h in c.prior_starts_utc)
        return cls(utc(time or c.start), c.initial_m3, c.initial_on, age, history)

    def validate(self, c: WaterScenario) -> None:
        utc(self.time)
        number(self.volume_m3, "volumen")
        if (
            self.volume_m3 > c.tank_m3
            or len(self.on) != 2
            or len(self.age_steps) != 2
            or len(self.starts) != 2
        ):
            raise ValueError("Estado observado incoherente")
        for on, age, history in zip(self.on, self.age_steps, self.starts, strict=True):
            if type(on) is not int or on not in (0, 1):
                raise ValueError("Estado de bomba inválido")
            integer(age, "duración")
            if any(utc(t) >= self.time for t in history) or tuple(sorted(set(history))) != history:
                raise ValueError("Historia de arranques inválida")


@dataclass(frozen=True)
class ForecastBundle:
    issued_at: datetime
    cutoff: datetime
    intervals: tuple[Interval, ...]
    model: str
    reserve_m3: float = 0

    def validate(self, c: WaterScenario, state: ObservedState) -> None:
        state.validate(c)
        if (
            not self.intervals
            or utc(self.issued_at) != state.time
            or utc(self.cutoff) > self.issued_at
        ):
            raise ValueError("Origen o límite de información incoherente")
        if any(row.time != state.time + k * c.step for k, row in enumerate(self.intervals)):
            raise ValueError("Serie desalineada")
        number(self.reserve_m3, "reserva")


def profile(c: WaterScenario, time: datetime) -> Interval:
    if c.announced_intervals:
        offset = (utc(time) - utc(c.start)) / c.step
        if offset.is_integer() and 0 <= offset < len(c.announced_intervals):
            return c.announced_intervals[int(offset)]
    h = utc(time).astimezone(ZoneInfo(c.timezone)).hour
    return Interval(
        time,
        c.demand_m3h_by_hour[h],
        c.base_kw_by_hour[h],
        c.tariff_usd_kwh_by_hour[h],
        c.capacity_kw,
        c.loss_m3h,
    )


def fixture(c: WaterScenario, state: ObservedState | None = None) -> ForecastBundle:
    time = (state or ObservedState.initial(c)).time
    return ForecastBundle(
        time,
        time,
        tuple(profile(c, time + k * c.step) for k in range(c.horizon_steps)),
        "fixture-known-v1",
    )
