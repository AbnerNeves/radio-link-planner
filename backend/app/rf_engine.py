"""Motor de cálculo de propagação RF, geometria geodésica, Fresnel e obstruções.

Implementação pura em Python (sem dependências externas além da biblioteca padrão)
para garantir transparência, facilidade de auditoria e testes unitários determinísticos.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

from .models import (
    CriticalPoint,
    LinkBudgetSummary,
    LinkCalculationRequest,
    LinkCalculationResponse,
    ObstacleInput,
    ProfilePoint,
)

EARTH_RADIUS_KM = 6371.0088
SPEED_OF_LIGHT_M_S = 299_792_458.0


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância geodésica sobre esfera WGS-84 média (em km)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Azimute geodésico inicial (0° = Norte, sentido horário)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlam = math.radians(lon2 - lon1)
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    bearing = math.degrees(math.atan2(y, x))
    return (bearing + 360.0) % 360.0


def interpolate_great_circle(
    lat1: float, lon1: float, lat2: float, lon2: float, num_points: int
) -> list[tuple[float, float]]:
    """Amostra `num_points` coordenadas ao longo do arco de círculo máximo entre A e B."""
    if num_points < 2:
        return [(lat1, lon1), (lat2, lon2)]

    phi1, lam1 = math.radians(lat1), math.radians(lon1)
    phi2, lam2 = math.radians(lat2), math.radians(lon2)
    delta = 2.0 * math.asin(
        min(
            1.0,
            math.sqrt(
                math.sin((phi2 - phi1) / 2.0) ** 2
                + math.cos(phi1) * math.cos(phi2) * math.sin((lam2 - lam1) / 2.0) ** 2
            ),
        )
    )

    if delta < 1e-12:
        return [(lat1, lon1) for _ in range(num_points)]

    sin_delta = math.sin(delta)
    coords: list[tuple[float, float]] = []
    for idx in range(num_points):
        f = idx / (num_points - 1)
        a = math.sin((1.0 - f) * delta) / sin_delta
        b = math.sin(f * delta) / sin_delta
        x = a * math.cos(phi1) * math.cos(lam1) + b * math.cos(phi2) * math.cos(lam2)
        y = a * math.cos(phi1) * math.sin(lam1) + b * math.cos(phi2) * math.sin(lam2)
        z = a * math.sin(phi1) + b * math.sin(phi2)
        lat = math.degrees(math.atan2(z, math.sqrt(x * x + y * y)))
        lon = math.degrees(math.atan2(y, x))
        coords.append((round(lat, 6), round(lon, 6)))
    return coords


def earth_bulge_m(d1_km: float, d2_km: float, k_factor: float) -> float:
    """Protuberância da Terra (m) considerando fator k de refratividade atmosférica."""
    if k_factor <= 0.0:
        return 0.0
    return (d1_km * d2_km) / (2.0 * k_factor * EARTH_RADIUS_KM) * 1000.0


def fresnel_radius_m(d1_km: float, d2_km: float, freq_mhz: float) -> float:
    """Raio da 1ª Zona de Fresnel (m) para d1, d2 em km e frequência em MHz."""
    total_km = d1_km + d2_km
    if total_km <= 0.0 or d1_km <= 0.0 or d2_km <= 0.0 or freq_mhz <= 0.0:
        return 0.0
    wavelength_m = SPEED_OF_LIGHT_M_S / (freq_mhz * 1e6)
    return math.sqrt(wavelength_m * (d1_km * 1000.0) * (d2_km * 1000.0) / (total_km * 1000.0))


def free_space_path_loss_db(distance_km: float, freq_mhz: float) -> float:
    """Perda de propagação no espaço livre (FSPL) em dB."""
    if distance_km <= 0.0 or freq_mhz <= 0.0:
        return 0.0
    return 32.4478 + 20.0 * math.log10(distance_km) + 20.0 * math.log10(freq_mhz)


def knife_edge_diffraction_db(nu: float) -> float:
    """Perda por difração em gume de faca conforme ITU-R P.526 (dB)."""
    if nu <= -0.78:
        return 0.0
    inner = math.sqrt((nu - 0.1) ** 2 + 1.0) + nu - 0.1
    if inner <= 0.0:
        return 0.0
    return max(0.0, 6.9 + 20.0 * math.log10(inner))


def vegetation_loss_db(
    freq_mhz: float,
    depth_m: float,
    intrusion_ratio: float,
    scale: float = 1.0,
) -> float:
    """Atenuação específica em vegetação/floresta (modelo ITU-R P.833 simplificado).

    - Taxa específica inicial gamma ≈ 0.2 * f(GHz)^0.3 dB/m (limitada a teto Am).
    - Atenuação máxima típica Am = min(35 dB, 10 + 12 * log10(1 + f_GHz)).
    - Ponderada pela fração de intrusão na 1ª Zona de Fresnel (0 a 1).
    """
    if depth_m <= 0.0 or intrusion_ratio <= 0.0:
        return 0.0
    f_ghz = max(0.05, freq_mhz / 1000.0)
    gamma = 0.22 * (f_ghz ** 0.35) * scale
    a_max = min(38.0, 12.0 + 14.0 * math.log10(1.0 + f_ghz)) * scale
    full_loss = a_max * (1.0 - math.exp(-(depth_m * gamma) / max(a_max, 1e-6)))
    clamped_intrusion = max(0.0, min(1.0, intrusion_ratio))
    return max(0.0, full_loss * clamped_intrusion)


def dbm_to_watts(dbm: float) -> float:
    return 10.0 ** ((dbm - 30.0) / 10.0)


def _interpolate_terrain_at_distance(
    distances_km: Sequence[float], elevations_m: Sequence[float], target_km: float
) -> float:
    if not distances_km:
        return 0.0
    if target_km <= distances_km[0]:
        return elevations_m[0]
    if target_km >= distances_km[-1]:
        return elevations_m[-1]
    for i in range(len(distances_km) - 1):
        d0, d1 = distances_km[i], distances_km[i + 1]
        if d0 <= target_km <= d1:
            t = 0.0 if d1 == d0 else (target_km - d0) / (d1 - d0)
            return elevations_m[i] + t * (elevations_m[i + 1] - elevations_m[i])
    return elevations_m[-1]


def calculate_radio_link(
    req: LinkCalculationRequest,
    profile_coords: Sequence[tuple[float, float]],
    elevations_m: Sequence[float],
    elevation_source: str,
    elevation_warning: str | None = None,
) -> LinkCalculationResponse:
    """Executa o cálculo completo de topografia, 1ª Zona de Fresnel, obstruções e Link Budget."""
    site_a = req.site_a
    site_b = req.site_b
    radio = req.radio

    distance_km = haversine_distance_km(site_a.lat, site_a.lon, site_b.lat, site_b.lon)
    if distance_km < 0.005:
        raise ValueError("Os pontos A e B devem estar separados por pelo menos 5 metros.")

    az_ab = initial_bearing_deg(site_a.lat, site_a.lon, site_b.lat, site_b.lon)
    az_ba = initial_bearing_deg(site_b.lat, site_b.lon, site_a.lat, site_a.lon)

    n = len(profile_coords)
    distances_km = [distance_km * i / (n - 1) for i in range(n)]

    elev_a = site_a.ground_elevation_m if site_a.ground_elevation_m is not None else elevations_m[0]
    elev_b = site_b.ground_elevation_m if site_b.ground_elevation_m is not None else elevations_m[-1]
    elev_list = list(elevations_m)
    elev_list[0] = elev_a
    elev_list[-1] = elev_b

    h_a = elev_a + site_a.tower_height_m
    h_b = elev_b + site_b.tower_height_m
    fresnel_req_ratio = radio.fresnel_clearance_pct / 100.0

    # Associa obstáculos ao índice mais próximo do perfil (para visualização no gráfico)
    valid_obstacles: list[ObstacleInput] = [
        obs for obs in req.obstacles if 0.0 < obs.distance_km < distance_km
    ]
    obs_height_by_idx = [0.0] * n
    for obs in valid_obstacles:
        depth_km = max(0.001, obs.depth_m / 1000.0)
        start_km = max(0.0, obs.distance_km)
        end_km = min(distance_km, start_km + depth_km)
        matched = False
        for i in range(1, n - 1):
            if start_km <= distances_km[i] <= end_km:
                obs_height_by_idx[i] = max(obs_height_by_idx[i], obs.height_m)
                matched = True
        if not matched:
            nearest_idx = min(range(1, n - 1), key=lambda i: abs(distances_km[i] - obs.distance_km))
            obs_height_by_idx[nearest_idx] = max(obs_height_by_idx[nearest_idx], obs.height_m)

    profile_points: list[ProfilePoint] = []
    max_fresnel_r1 = 0.0
    min_clearance_m = float("inf")
    min_clearance_pct = float("inf")
    dominant_terrain_nu = -10.0
    dominant_terrain_point: ProfilePoint | None = None

    for idx in range(n):
        d1 = distances_km[idx]
        d2 = max(0.0, distance_km - d1)
        lat, lon = profile_coords[idx]
        terr = elev_list[idx]
        bulge = earth_bulge_m(d1, d2, radio.k_factor)
        eff_terr = terr + bulge
        obs_h = obs_height_by_idx[idx]
        top_h = eff_terr + obs_h
        los_h = h_a + (h_b - h_a) * (d1 / distance_km)
        r1 = fresnel_radius_m(d1, d2, radio.frequency_mhz)
        max_fresnel_r1 = max(max_fresnel_r1, r1)

        clearance_m = los_h - top_h
        if idx in (0, n - 1) or r1 <= 1e-6:
            clearance_pct = 100.0
            nu = -10.0
            diff_loss = 0.0
        else:
            clearance_pct = (clearance_m / r1) * 100.0
            nu = -math.sqrt(2.0) * (clearance_m / r1)
            diff_loss = knife_edge_diffraction_db(nu)
            if clearance_m < min_clearance_m:
                min_clearance_m = clearance_m
            if clearance_pct < min_clearance_pct:
                min_clearance_pct = clearance_pct

            # Avalia terreno puro separadamente para identificar obstruções topográficas
            terr_clearance = los_h - eff_terr
            terr_nu = -math.sqrt(2.0) * (terr_clearance / r1)
            if terr_nu > dominant_terrain_nu:
                dominant_terrain_nu = terr_nu
                dominant_terrain_point = ProfilePoint(
                    index=idx,
                    distance_km=round(d1, 3),
                    lat=lat,
                    lon=lon,
                    terrain_m=round(terr, 2),
                    earth_bulge_m=round(bulge, 2),
                    effective_terrain_m=round(eff_terr, 2),
                    obstacle_height_m=0.0,
                    total_obstruction_top_m=round(eff_terr, 2),
                    los_height_m=round(los_h, 2),
                    fresnel_r1_m=round(r1, 2),
                    fresnel_upper_m=round(los_h + r1, 2),
                    fresnel_lower_m=round(los_h - r1, 2),
                    fresnel_critical_lower_m=round(los_h - r1 * fresnel_req_ratio, 2),
                    clearance_m=round(terr_clearance, 2),
                    clearance_pct=round((terr_clearance / r1) * 100.0, 1),
                    diffraction_nu=round(terr_nu, 3),
                    diffraction_loss_db=round(knife_edge_diffraction_db(terr_nu), 2),
                )

        profile_points.append(
            ProfilePoint(
                index=idx,
                distance_km=round(d1, 3),
                lat=lat,
                lon=lon,
                terrain_m=round(terr, 2),
                earth_bulge_m=round(bulge, 2),
                effective_terrain_m=round(eff_terr, 2),
                obstacle_height_m=round(obs_h, 2),
                total_obstruction_top_m=round(top_h, 2),
                los_height_m=round(los_h, 2),
                fresnel_r1_m=round(r1, 2),
                fresnel_upper_m=round(los_h + r1, 2),
                fresnel_lower_m=round(los_h - r1, 2),
                fresnel_critical_lower_m=round(los_h - r1 * fresnel_req_ratio, 2),
                clearance_m=round(clearance_m, 2),
                clearance_pct=round(clearance_pct, 1),
                diffraction_nu=round(nu, 3),
                diffraction_loss_db=round(diff_loss, 2),
            )
        )

    if min_clearance_m == float("inf"):
        min_clearance_m = 0.0
        min_clearance_pct = 100.0

    # Avaliação detalhada de cada obstáculo explícito + terreno dominante
    critical_points: list[CriticalPoint] = []
    diffraction_candidates: list[float] = []
    if dominant_terrain_point is not None:
        terr_loss = dominant_terrain_point.diffraction_loss_db
        diffraction_candidates.append(terr_loss)
        if (
            dominant_terrain_point.clearance_pct < radio.fresnel_clearance_pct
            or terr_loss > 0.0
        ):
            sev = (
                "critico"
                if dominant_terrain_point.clearance_pct < 0.0 or terr_loss >= 6.0
                else "alerta"
            )
            critical_points.append(
                CriticalPoint(
                    label="Terreno (ponto crítico)",
                    kind="terreno",
                    distance_km=dominant_terrain_point.distance_km,
                    terrain_m=dominant_terrain_point.terrain_m,
                    obstacle_height_m=0.0,
                    fresnel_r1_m=dominant_terrain_point.fresnel_r1_m,
                    clearance_m=dominant_terrain_point.clearance_m,
                    clearance_pct=dominant_terrain_point.clearance_pct,
                    associated_loss_db=round(terr_loss, 2),
                    severity=sev,
                )
            )

    total_veg_loss = 0.0
    total_building_clutter = 0.0
    total_other_loss = 0.0

    for obs in valid_obstacles:
        d1 = obs.distance_km
        d2 = max(0.001, distance_km - d1)
        terr_m = _interpolate_terrain_at_distance(distances_km, elev_list, d1)
        bulge_m = earth_bulge_m(d1, d2, radio.k_factor)
        eff_terr_m = terr_m + bulge_m
        top_m = eff_terr_m + obs.height_m
        los_m = h_a + (h_b - h_a) * (d1 / distance_km)
        r1 = fresnel_radius_m(d1, d2, radio.frequency_mhz)
        clearance_m = los_m - top_m
        clearance_pct = (clearance_m / r1) * 100.0 if r1 > 1e-6 else 100.0
        nu = -math.sqrt(2.0) * (clearance_m / r1) if r1 > 1e-6 else -10.0

        min_clearance_m = min(min_clearance_m, clearance_m)
        min_clearance_pct = min(min_clearance_pct, clearance_pct)

        base_diff = knife_edge_diffraction_db(nu)
        assoc_loss = 0.0

        if obs.type == "predio":
            clutter = (
                radio.building_clutter_db
                if clearance_pct < radio.fresnel_clearance_pct
                else 0.0
            )
            diffraction_candidates.append(base_diff)
            total_building_clutter += clutter + obs.extra_loss_db
            assoc_loss = base_diff + clutter + obs.extra_loss_db
        elif obs.type == "floresta":
            # Intrusão na 1ª Zona de Fresnel (0 quando folga >= 100% F1, 1 quando <= 0% F1)
            intrusion = max(0.0, min(1.0, (r1 - clearance_m) / max(r1, 1e-6)))
            veg = vegetation_loss_db(
                radio.frequency_mhz,
                obs.depth_m,
                intrusion,
                scale=radio.forest_specific_atten_scale,
            )
            # Copa densa também contribui com parcela de difração quando penetra acima da LOS
            canopy_diff = base_diff * 0.5 if clearance_m < 0.0 else 0.0
            diffraction_candidates.append(canopy_diff)
            total_veg_loss += veg + obs.extra_loss_db
            assoc_loss = veg + canopy_diff + obs.extra_loss_db
        else:
            diffraction_candidates.append(base_diff)
            total_other_loss += obs.extra_loss_db
            assoc_loss = base_diff + obs.extra_loss_db

        if clearance_pct < 0.0 or assoc_loss >= 6.0:
            sev = "critico"
        elif clearance_pct < radio.fresnel_clearance_pct or assoc_loss > 0.5:
            sev = "alerta"
        else:
            sev = "ok"

        critical_points.append(
            CriticalPoint(
                label=obs.name,
                kind=obs.type,
                distance_km=round(d1, 3),
                terrain_m=round(terr_m, 2),
                obstacle_height_m=round(obs.height_m, 2),
                fresnel_r1_m=round(r1, 2),
                clearance_m=round(clearance_m, 2),
                clearance_pct=round(clearance_pct, 1),
                associated_loss_db=round(assoc_loss, 2),
                severity=sev,
            )
        )

    # Ordena pontos críticos por pior folga percentual (e maior perda)
    critical_points.sort(key=lambda cp: (cp.clearance_pct, -cp.associated_loss_db))

    # Se não houve nenhum ponto crítico ou obstáculo, inclui o ponto mais próximo do feixe
    if not critical_points and dominant_terrain_point is not None:
        critical_points.append(
            CriticalPoint(
                label="Terreno (menor folga)",
                kind="terreno",
                distance_km=dominant_terrain_point.distance_km,
                terrain_m=dominant_terrain_point.terrain_m,
                obstacle_height_m=0.0,
                fresnel_r1_m=dominant_terrain_point.fresnel_r1_m,
                clearance_m=dominant_terrain_point.clearance_m,
                clearance_pct=dominant_terrain_point.clearance_pct,
                associated_loss_db=0.0,
                severity="ok",
            )
        )

    # Combinação de difração (obstáculo dominante + 50% do segundo maior para aproximação Deygout simplificada)
    sorted_diffs = sorted([d for d in diffraction_candidates if d > 0.0], reverse=True)
    if not sorted_diffs:
        total_diffraction_loss = 0.0
    elif len(sorted_diffs) == 1:
        total_diffraction_loss = sorted_diffs[0]
    else:
        total_diffraction_loss = sorted_diffs[0] + 0.5 * sorted_diffs[1]

    fspl = free_space_path_loss_db(distance_km, radio.frequency_mhz)
    total_path_loss = (
        fspl
        + total_diffraction_loss
        + total_veg_loss
        + total_building_clutter
        + total_other_loss
    )
    eirp = radio.tx_power_dbm - radio.cable_loss_a_db + radio.antenna_a_gain_dbi
    rx_level = eirp - total_path_loss + radio.antenna_b_gain_dbi - radio.cable_loss_b_db
    fade_margin = rx_level - radio.rx_sensitivity_dbm
    margin_delta = fade_margin - radio.target_fade_margin_db

    # Critérios de veredito técnico
    reasons: list[str] = []
    has_margin = fade_margin >= radio.target_fade_margin_db
    has_fresnel = min_clearance_pct >= radio.fresnel_clearance_pct
    has_los = min_clearance_m > 0.0

    if not has_los:
        reasons.append(
            f"Bloqueio direto da Linha de Visada (LOS): folga mínima de {min_clearance_m:.1f} m "
            f"({min_clearance_pct:.1f}% da 1ª Zona de Fresnel)."
        )
    elif not has_fresnel:
        reasons.append(
            f"Obstrução parcial da 1ª Zona de Fresnel: folga mínima de {min_clearance_pct:.1f}% "
            f"(exigido {radio.fresnel_clearance_pct:.0f}%)."
        )
    else:
        reasons.append(
            f"1ª Zona de Fresnel desobstruída: folga mínima de {min_clearance_pct:.1f}% "
            f"({min_clearance_m:.1f} m), acima do critério de {radio.fresnel_clearance_pct:.0f}%."
        )

    if not has_margin:
        reasons.append(
            f"Margem de desvanecimento insuficiente: {fade_margin:.2f} dB obtidos contra "
            f"{radio.target_fade_margin_db:.2f} dB alvo (déficit de {abs(margin_delta):.2f} dB)."
        )
    else:
        reasons.append(
            f"Margem de desvanecimento atendida: {fade_margin:.2f} dB obtidos "
            f"(+{margin_delta:.2f} dB acima da meta de {radio.target_fade_margin_db:.2f} dB)."
        )

    crit_obs = [cp for cp in critical_points if cp.severity == "critico" and cp.kind != "terreno"]
    if crit_obs:
        top_obs = crit_obs[0]
        reasons.append(
            f"Obstáculo crítico detectado: {top_obs.label} ({top_obs.kind}) no km {top_obs.distance_km:.2f} "
            f"com perda associada de {top_obs.associated_loss_db:.2f} dB."
        )

    # APROVADO exige margem atendida E critério de Fresnel atendido
    approved = has_margin and has_fresnel
    status = "APROVADO" if approved else "REPROVADO"
    verdict_label = (
        "APROVADO — FECHA O ENLACE"
        if approved
        else "REPROVADO — FALHA NO ENLACE"
    )

    budget = LinkBudgetSummary(
        tx_power_dbm=round(radio.tx_power_dbm, 2),
        tx_power_w=round(dbm_to_watts(radio.tx_power_dbm), 4),
        cable_loss_a_db=round(radio.cable_loss_a_db, 2),
        antenna_a_gain_dbi=round(radio.antenna_a_gain_dbi, 2),
        eirp_dbm=round(eirp, 2),
        fspl_db=round(fspl, 2),
        diffraction_loss_db=round(total_diffraction_loss, 2),
        vegetation_loss_db=round(total_veg_loss, 2),
        building_clutter_loss_db=round(total_building_clutter, 2),
        other_obstacle_loss_db=round(total_other_loss, 2),
        total_path_loss_db=round(total_path_loss, 2),
        antenna_b_gain_dbi=round(radio.antenna_b_gain_dbi, 2),
        cable_loss_b_db=round(radio.cable_loss_b_db, 2),
        rx_level_dbm=round(rx_level, 2),
        rx_sensitivity_dbm=round(radio.rx_sensitivity_dbm, 2),
        fade_margin_obtained_db=round(fade_margin, 2),
        fade_margin_target_db=round(radio.target_fade_margin_db, 2),
        margin_delta_db=round(margin_delta, 2),
    )

    formulas = [
        {
            "name": "Perda no Espaço Livre (FSPL)",
            "formula": "FSPL (dB) = 32.45 + 20·log10(D_km) + 20·log10(f_MHz)",
        },
        {
            "name": "1ª Zona de Fresnel",
            "formula": "F1 (m) = sqrt(λ · d1 · d2 / D), com λ = c / f",
        },
        {
            "name": "Curvatura da Terra (Fator k)",
            "formula": "h_bulge (m) = (d1 · d2) / (2 · k · R_e) × 1000, R_e = 6371.01 km",
        },
        {
            "name": "Difração em Gume de Faca (ITU-R P.526)",
            "formula": "J(ν) = 6.9 + 20·log10(sqrt((ν - 0.1)² + 1) + ν - 0.1), para ν > -0.78",
        },
        {
            "name": "Atenuação em Vegetação (ITU-R P.833)",
            "formula": "L_veg = Am · (1 - exp(-d_v · γ / Am)) · fração_intrusão_F1",
        },
        {
            "name": "Balanço do Enlace (Link Budget)",
            "formula": "Rx = Tx - L_caboA + G_A - (FSPL + L_dif + L_veg + L_clutter) + G_B - L_caboB",
        },
    ]

    return LinkCalculationResponse(
        status=status,
        verdict_label=verdict_label,
        reasons=reasons,
        distance_km=round(distance_km, 3),
        azimuth_ab_deg=round(az_ab, 2),
        azimuth_ba_deg=round(az_ba, 2),
        elevation_source=elevation_source,
        elevation_warning=elevation_warning,
        site_a_total_height_m=round(h_a, 2),
        site_b_total_height_m=round(h_b, 2),
        max_fresnel_r1_m=round(max_fresnel_r1, 2),
        min_clearance_m=round(min_clearance_m, 2),
        min_clearance_pct=round(min_clearance_pct, 1),
        budget=budget,
        critical_points=critical_points,
        profile=profile_points,
        formulas=formulas,
    )
