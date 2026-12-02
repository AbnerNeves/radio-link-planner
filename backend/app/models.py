"""Modelos Pydantic compatíveis com Pydantic v1 e v2 para a API de enlace RF."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, validator


class SiteInput(BaseModel):
    name: str = Field(default="Ponto", max_length=80)
    lat: float = Field(..., ge=-90.0, le=90.0, description="Latitude WGS-84 em graus decimais")
    lon: float = Field(..., ge=-180.0, le=180.0, description="Longitude WGS-84 em graus decimais")
    ground_elevation_m: Optional[float] = Field(
        default=None, description="Altitude do terreno (m acima do nível do mar)"
    )
    tower_height_m: float = Field(default=20.0, ge=0.0, le=600.0, description="Altura da torre AGL (m)")


class AntennaSpec(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    manufacturer: str = Field(default="Genérico", max_length=80)
    gain_dbi: float = Field(..., ge=-10.0, le=70.0)
    freq_min_mhz: float = Field(..., gt=0.0, le=300000.0)
    freq_max_mhz: float = Field(..., gt=0.0, le=300000.0)
    polarization: str = Field(default="Vertical/Horizontal", max_length=40)
    beamwidth_deg: Optional[float] = Field(default=None, gt=0.0, le=360.0)
    source: str = Field(default="catalogo", max_length=32)

    @validator("freq_max_mhz")
    def check_freq_range(cls, v: float, values: dict) -> float:
        freq_min = values.get("freq_min_mhz")
        if freq_min is not None and v < freq_min:
            raise ValueError("freq_max_mhz deve ser maior ou igual a freq_min_mhz")
        return v


class ObstacleInput(BaseModel):
    id: str = Field(default="obs-1", max_length=64)
    name: str = Field(default="Obstáculo", max_length=80)
    type: Literal["predio", "floresta", "outro"] = "predio"
    distance_km: float = Field(..., ge=0.0, description="Distância a partir do Ponto A (km)")
    height_m: float = Field(..., ge=0.0, le=1000.0, description="Altura do obstáculo acima do solo (m)")
    depth_m: float = Field(
        default=40.0,
        ge=1.0,
        le=5000.0,
        description="Profundidade/extensão do obstáculo ao longo do enlace (m), usada em vegetação",
    )
    extra_loss_db: float = Field(
        default=0.0,
        ge=0.0,
        le=60.0,
        description="Perda adicional configurável pelo usuário (dB)",
    )
    lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    lon: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class RadioParams(BaseModel):
    frequency_mhz: float = Field(default=5800.0, gt=30.0, le=100000.0)
    tx_power_dbm: float = Field(default=27.0, ge=-30.0, le=80.0)
    cable_loss_a_db: float = Field(default=2.0, ge=0.0, le=40.0)
    cable_loss_b_db: float = Field(default=2.0, ge=0.0, le=40.0)
    rx_sensitivity_dbm: float = Field(default=-82.0, ge=-150.0, le=0.0)
    target_fade_margin_db: float = Field(default=15.0, ge=0.0, le=60.0)
    antenna_a_gain_dbi: float = Field(default=28.0, ge=-10.0, le=70.0)
    antenna_b_gain_dbi: float = Field(default=28.0, ge=-10.0, le=70.0)
    antenna_a_name: str = Field(default="Antena A")
    antenna_b_name: str = Field(default="Antena B")
    k_factor: float = Field(default=1.333, ge=0.4, le=10.0)
    fresnel_clearance_pct: float = Field(default=60.0, ge=0.0, le=100.0)
    building_clutter_db: float = Field(default=3.0, ge=0.0, le=30.0)
    forest_specific_atten_scale: float = Field(default=1.0, ge=0.1, le=3.0)


class LinkCalculationRequest(BaseModel):
    site_a: SiteInput
    site_b: SiteInput
    radio: RadioParams
    obstacles: list[ObstacleInput] = Field(default_factory=list)
    profile_samples: int = Field(default=60, ge=20, le=100)
    custom_elevations_m: Optional[list[float]] = Field(
        default=None,
        description="Perfil de elevações fornecido manualmente/externamente (opcional)",
    )


class ProfilePoint(BaseModel):
    index: int
    distance_km: float
    lat: float
    lon: float
    terrain_m: float
    earth_bulge_m: float
    effective_terrain_m: float
    obstacle_height_m: float
    total_obstruction_top_m: float
    los_height_m: float
    fresnel_r1_m: float
    fresnel_upper_m: float
    fresnel_lower_m: float
    fresnel_critical_lower_m: float
    clearance_m: float
    clearance_pct: float
    diffraction_nu: float
    diffraction_loss_db: float


class CriticalPoint(BaseModel):
    label: str
    kind: str
    distance_km: float
    terrain_m: float
    obstacle_height_m: float
    fresnel_r1_m: float
    clearance_m: float
    clearance_pct: float
    associated_loss_db: float
    severity: Literal["ok", "alerta", "critico"]


class LinkBudgetSummary(BaseModel):
    tx_power_dbm: float
    tx_power_w: float
    cable_loss_a_db: float
    antenna_a_gain_dbi: float
    eirp_dbm: float
    fspl_db: float
    diffraction_loss_db: float
    vegetation_loss_db: float
    building_clutter_loss_db: float
    other_obstacle_loss_db: float
    total_path_loss_db: float
    antenna_b_gain_dbi: float
    cable_loss_b_db: float
    rx_level_dbm: float
    rx_sensitivity_dbm: float
    fade_margin_obtained_db: float
    fade_margin_target_db: float
    margin_delta_db: float


class LinkCalculationResponse(BaseModel):
    status: Literal["APROVADO", "REPROVADO"]
    verdict_label: str
    reasons: list[str]
    distance_km: float
    azimuth_ab_deg: float
    azimuth_ba_deg: float
    elevation_source: str
    elevation_warning: Optional[str] = None
    site_a_total_height_m: float
    site_b_total_height_m: float
    max_fresnel_r1_m: float
    min_clearance_m: float
    min_clearance_pct: float
    budget: LinkBudgetSummary
    critical_points: list[CriticalPoint]
    profile: list[ProfilePoint]
    formulas: list[dict[str, str]]
