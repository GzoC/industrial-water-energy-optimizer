"""Direct multi-step Ridge with features available at each origin, and seasonal baselines."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .contracts import ForecastBundle, WaterScenario, profile

MODEL_VERSION = "water-direct-v2"
GENERATOR = {
    "version": "synthetic-v1",
    "warmup_days": 8,
    "fit_days": 60,
    "selection_days": 20,
    "calibration_days": 20,
    "test_days": 20,
}


def generate(c: WaterScenario) -> pd.DataFrame:
    day = 1440 // c.step_minutes
    size = (8 + 60 + 20 + 20 + 20) * day
    time = pd.date_range(c.start, periods=size, freq=pd.Timedelta(c.step)).tz_convert("UTC")
    local = time.tz_convert(c.timezone)
    rng = np.random.default_rng(c.seed)

    def correlated(rho: float, sd: float) -> np.ndarray:
        noise = rng.normal(0, sd, size)
        series = np.zeros(size)
        for k in range(1, size):
            series[k] = rho * series[k - 1] + noise[k]
        return series

    base = np.take(c.base_kw_by_hour, local.hour)
    demand = np.take(c.demand_m3h_by_hour, local.hour) * np.where(
        local.dayofweek < 5, c.generator.weekday_multiplier, c.generator.weekend_multiplier
    )
    demand = np.maximum(
        0,
        demand
        + correlated(c.generator.demand_ar, c.generator.demand_innovation_m3h)
        + rng.normal(0, c.generator.demand_white_m3h, size),
    )
    return pd.DataFrame(
        {
            "time": time,
            "demand_m3h": demand,
            "base_kw": np.maximum(
                0, base + correlated(c.generator.base_ar, c.generator.base_innovation_kw)
            ),
        }
    )


@dataclass
class History:
    data: pd.DataFrame
    c: WaterScenario

    def __post_init__(self):
        if tuple(self.data.columns) != ("time", "demand_m3h", "base_kw"):
            raise ValueError("Columnas de serie desconocidas o faltantes")
        self.times = pd.DatetimeIndex(self.data.time)
        if (
            self.times.tz is None
            or self.times[0].to_pydatetime() != pd.Timestamp(self.c.start).to_pydatetime()
            or not (self.times[1:] - self.times[:-1] == self.c.step).all()
        ):
            raise ValueError("Origen, zona o cadencia de la serie inválidos")
        self.demand = self.data.demand_m3h.to_numpy(dtype=float)
        self.base = self.data.base_kw.to_numpy(dtype=float)
        if (
            any(
                not pd.api.types.is_numeric_dtype(self.data[key])
                or pd.api.types.is_bool_dtype(self.data[key])
                for key in ("demand_m3h", "base_kw")
            )
            or not np.isfinite(self.data[["demand_m3h", "base_kw"]]).all().all()
            or np.any(self.demand < 0)
            or np.any(self.base < 0)
        ):
            raise ValueError("Serie numérica inválida")
        self.day = 1440 // self.c.step_minutes
        if len(self.data) != 128 * self.day:
            raise ValueError("La evaluación congelada requiere 128 días transcurridos")
        expanded = pd.date_range(
            self.times[0],
            periods=len(self.times) + self.c.horizon_steps,
            freq=pd.Timedelta(self.c.step),
        ).tz_convert(self.c.timezone)
        self.hour = np.asarray(expanded.hour)
        self.weekend = np.asarray(expanded.dayofweek >= 5, dtype=float)
        self.announced = np.take(self.c.demand_m3h_by_hour, self.hour)

    def origins(self, block: str, horizon: int) -> np.ndarray:
        start, end = {
            "fit": (8, 68),
            "selection": (68, 88),
            "calibration": (88, 108),
            "test": (108, 128),
        }[block]
        return np.arange(start * self.day, end * self.day - horizon + 1)

    def features(
        self, origins: np.ndarray, horizon: int, *, observed_demand: np.ndarray | None = None
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        demand = self.demand if observed_demand is None else observed_demand
        origin = np.asarray(origins)[:, None]
        ahead = np.arange(horizon)[None, :]
        target = origin + ahead
        daily = demand[origin - self.day + ahead % self.day]
        weekly = demand[origin - 7 * self.day + ahead % (7 * self.day)]
        residual = demand[origin - 1] - self.announced[origin - 1]
        last_hour = np.mean(
            [demand[origin - j] for j in range(1, max(1, 60 // self.c.step_minutes) + 1)],
            axis=0,
        )
        hour = 2 * np.pi * self.hour[target] / 24
        features = np.stack(
            np.broadcast_arrays(
                self.announced[target],
                self.weekend[target] * self.announced[target],
                daily,
                weekly,
                np.cos(hour),
                np.sin(hour),
                residual * (0.88**ahead),
                last_hour * (0.88**ahead),
            ),
            axis=-1,
        )
        return features, daily, weekly


@dataclass
class Forecaster:
    history: History
    ridge: object
    seasonal: str
    selected: str
    reserves: dict
    metrics: dict

    available_at: pd.Timestamp

    def check_operational_origin(self, index: int) -> None:
        if not 0 <= index < len(self.history.times):
            raise ValueError("Origen fuera de la serie disponible")
        if self.history.times[index] < self.available_at:
            raise ValueError(
                f"Controlador congelado disponible desde {self.available_at.isoformat()}"
            )

    def predict(
        self, index: int, model: str | None = None, *, observed_demand: np.ndarray | None = None
    ) -> ForecastBundle:
        h = self.history
        model = model or self.selected
        self.check_operational_origin(index)
        if observed_demand is not None and len(observed_demand) != index:
            raise ValueError("La historia observada debe terminar justo antes del origen")
        x, d, w = h.features(
            np.asarray([index]), h.c.horizon_steps, observed_demand=observed_demand
        )
        pred = predictions(self.ridge, model, x, d, w)[0]
        time = h.times[index].to_pydatetime()
        rows = tuple(
            replace(profile(h.c, time + k * h.c.step), demand_m3h=float(v))
            for k, v in enumerate(pred)
        )
        # Interval [index-1,index) is the newest completed observation.
        return ForecastBundle(time, time, rows, model + "@" + MODEL_VERSION)


def predictions(ridge, model, x, d, w):
    if model == "daily":
        return d
    if model == "weekly":
        return w
    if model != "ridge":
        raise ValueError(f"Modelo desconocido: {model}")
    return np.maximum(0, ridge.predict(x.reshape(-1, x.shape[-1])).reshape(d.shape))


def scores(actual, pred) -> dict:
    err = pred - actual
    den = float(np.abs(actual).sum())
    return {
        "mae_m3h": float(np.abs(err).mean()),
        "rmse_m3h": float(np.sqrt((err**2).mean())),
        "bias_m3h": float(err.mean()),
        "wape": float(np.abs(err).sum() / den) if den else None,
        "count": int(actual.size),
    }


def train(c: WaterScenario, data: pd.DataFrame) -> Forecaster:
    if 60 % c.step_minutes:
        raise ValueError(
            "El pronóstico requiere intervalos que dividan exactamente 60 minutos para las ventanas de 1 y 4 horas"
        )
    history = History(data, c)
    horizon = history.day
    if c.horizon_steps > horizon:
        raise ValueError("El pronóstico R01 admite horizontes de hasta 24 horas")
    blocks = {}
    for name in ("fit", "selection", "calibration", "test"):
        origins = history.origins(name, horizon)
        blocks[name] = {
            "first_origin": history.times[origins[0]].isoformat(),
            "last_origin": history.times[origins[-1]].isoformat(),
            "last_target_exclusive": (
                history.times[origins[-1] + horizon - 1] + c.step
            ).isoformat(),
            "complete_origins": len(origins),
        }
    # Training origins hourly, validation/calibration/test at every complete 15-minute origin.
    origins = history.origins("fit", horizon)[:: max(1, 60 // c.step_minutes)]
    x, _, _ = history.features(origins, horizon)
    y = history.demand[origins[:, None] + np.arange(horizon)]
    ridge = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
    ridge.fit(x.reshape(-1, x.shape[-1]), y.ravel())
    models = ("daily", "weekly", "ridge")
    metrics = {
        "model_version": MODEL_VERSION,
        "cuts": blocks,
        "generator": dict(GENERATOR, **asdict(c.generator)),
        "seed": c.seed,
        "fit_origins_used": len(origins),
        "by_block": {},
    }
    reserves = {}
    hour_steps = max(1, 60 // c.step_minutes)
    for block in ("selection", "calibration", "test"):
        origins = history.origins(block, horizon)
        x, d, w = history.features(origins, horizon)
        actual = history.demand[origins[:, None] + np.arange(horizon)]
        report = {}
        for name in models:
            pred = predictions(ridge, name, x, d, w)
            err = (pred - actual) * c.hours
            report[name] = scores(actual, pred)
            if block == "calibration":
                reserves[name] = float(
                    np.quantile(np.abs(err[:, :hour_steps].sum(axis=1)), 0.9, method="higher")
                )
            if block == "test":
                report[name]["volume_errors"] = {
                    f"{hours}h": {"bias_m3": float(v.mean()), "mae_m3": float(np.abs(v).mean())}
                    for hours, v in [(1, err[:, :hour_steps].sum(axis=1)), (24, err.sum(axis=1))]
                }
                report[name]["by_horizon"] = [
                    dict(horizon_step=k + 1, **scores(actual[:, k], pred[:, k]))
                    for k in range(horizon)
                ]
                bands = {
                    "below_30": actual < 30,
                    "30_to_45": (actual >= 30) & (actual < 45),
                    "45_and_above": actual >= 45,
                }
                report[name]["by_demand_m3h"] = {
                    key: scores(actual[m], pred[m]) if m.any() else None for key, m in bands.items()
                }
                report[name]["realized_1h_coverage"] = float(
                    np.mean(np.abs(err[:, :hour_steps].sum(axis=1)) <= reserves[name])
                )
        metrics["by_block"][block] = report
        if block == "selection":
            seasonal = min(models[:2], key=lambda name: report[name]["mae_m3h"])
            selected = min((seasonal, "ridge"), key=lambda name: report[name]["mae_m3h"])
    metrics.update(
        selected=selected,
        seasonal_reference=seasonal,
        reserve_m3=reserves,
        quantile_method="higher",
    )
    available_at = pd.Timestamp(blocks["calibration"]["last_target_exclusive"])
    metrics["operational_available_at"] = available_at.isoformat()
    return Forecaster(history, ridge, seasonal, selected, reserves, metrics, available_at)
