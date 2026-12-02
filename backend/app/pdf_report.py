"""Geração de gráfico PNG do perfil de enlace (Matplotlib) e relatório PDF (ReportLab)."""

from __future__ import annotations

import io
from datetime import datetime, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .models import LinkCalculationRequest, LinkCalculationResponse

OBS_COLORS = {
    "predio": "#d97706",
    "floresta": "#15803d",
    "outro": "#475569",
}


def render_profile_png(
    req: LinkCalculationRequest, res: LinkCalculationResponse
) -> bytes:
    """Renderiza o gráfico do perfil topográfico + Fresnel + obstáculos em PNG de alta resolução."""
    distances = [p.distance_km for p in res.profile]
    eff_terr = [p.effective_terrain_m for p in res.profile]
    los = [p.los_height_m for p in res.profile]
    f1_upper = [p.fresnel_upper_m for p in res.profile]
    f1_lower = [p.fresnel_lower_m for p in res.profile]
    f1_crit = [p.fresnel_critical_lower_m for p in res.profile]

    fig, ax = plt.subplots(figsize=(10.5, 4.4), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    base_y = min(min(eff_terr), min(f1_lower)) - 15.0

    # Terreno com curvatura (fator k)
    ax.fill_between(distances, base_y, eff_terr, color="#cbd5e1", alpha=0.85, label=f"Terreno (k = {req.radio.k_factor:.3f})")
    ax.plot(distances, eff_terr, color="#475569", linewidth=1.4)

    # 1ª Zona de Fresnel (100%) e faixa crítica configurada
    ax.fill_between(
        distances,
        f1_lower,
        f1_upper,
        color="#0284c7",
        alpha=0.14,
        label="1ª Zona de Fresnel (100%)",
    )
    ax.plot(distances, f1_lower, color="#0284c7", linestyle="--", linewidth=1.0)
    ax.plot(
        distances,
        f1_crit,
        color="#0369a1",
        linestyle=":",
        linewidth=1.3,
        label=f"Limite crítico ({req.radio.fresnel_clearance_pct:.0f}% F1)",
    )

    # Linha de Visada (LOS)
    ax.plot(distances, los, color="#0f172a", linewidth=1.8, label="Linha de Visada (LOS)")

    # Torres A e B
    ax.plot(
        [0.0, 0.0],
        [res.profile[0].effective_terrain_m, res.site_a_total_height_m],
        color="#0f766e",
        linewidth=3.0,
        label=f"Torre A ({req.site_a.tower_height_m:.0f} m)",
    )
    ax.plot(
        [res.distance_km, res.distance_km],
        [res.profile[-1].effective_terrain_m, res.site_b_total_height_m],
        color="#b45309",
        linewidth=3.0,
        label=f"Torre B ({req.site_b.tower_height_m:.0f} m)",
    )

    # Obstáculos posicionados (representando altura e extensão/profundidade real ao longo do terreno)
    min_visual_km = max(res.distance_km * 0.008, 0.02)
    plotted_types: set[str] = set()

    def _interp_eff(target_km: float) -> float:
        if target_km <= distances[0]:
            return eff_terr[0]
        if target_km >= distances[-1]:
            return eff_terr[-1]
        for idx in range(len(distances) - 1):
            d0, d1 = distances[idx], distances[idx + 1]
            if d0 <= target_km <= d1:
                t = 0.0 if d1 == d0 else (target_km - d0) / (d1 - d0)
                return eff_terr[idx] + t * (eff_terr[idx + 1] - eff_terr[idx])
        return eff_terr[-1]

    for obs in req.obstacles:
        if 0.0 < obs.distance_km < res.distance_km:
            depth_km = max(obs.depth_m / 1000.0, min_visual_km)
            start_km = max(0.0, obs.distance_km)
            end_km = min(res.distance_km, start_km + depth_km)
            span_x = [start_km] + [d for d in distances if start_km < d < end_km] + [end_km]
            span_base = [_interp_eff(d) for d in span_x]
            span_top = [b + obs.height_m for b in span_base]

            color = OBS_COLORS.get(obs.type, "#475569")
            lbl = f"Obstáculo: {obs.type}" if obs.type not in plotted_types else None
            plotted_types.add(obs.type)
            ax.fill_between(
                span_x,
                span_base,
                span_top,
                color=color,
                edgecolor="#1e293b",
                linewidth=0.8,
                alpha=0.88,
                zorder=5,
                label=lbl,
            )
            depth_lbl = f"{obs.depth_m / 1000.0:.2f}km" if obs.depth_m >= 1000.0 else f"{obs.depth_m:.0f}m"
            mid_km = (start_km + end_km) / 2.0
            ax.annotate(
                f"{obs.name} ({obs.height_m:.0f}m × {depth_lbl})",
                xy=(mid_km, max(span_top)),
                xytext=(0, 6),
                textcoords="offset points",
                ha="center",
                fontsize=7.3,
                color="#0f172a",
                fontweight="bold",
            )

    ax.set_title(
        f"Perfil do Enlace Ponto-a-Ponto: {req.site_a.name} → {req.site_b.name} "
        f"({res.distance_km:.2f} km | {req.radio.frequency_mhz:.1f} MHz)",
        fontsize=10.5,
        fontweight="bold",
        color="#0f172a",
        pad=10,
    )
    ax.set_xlabel("Distância a partir do Ponto A (km)", fontsize=9, color="#334155")
    ax.set_ylabel("Cota efetiva (m acima do nível do mar)", fontsize=9, color="#334155")
    ax.grid(True, linestyle="-", alpha=0.25, color="#94a3b8")
    ax.set_xlim(0.0, res.distance_km)
    ax.set_ylim(bottom=base_y)
    ax.legend(loc="upper right", fontsize=7.5, framealpha=0.92, ncol=2)

    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=180)
    plt.close(fig)
    return buf.getvalue()


def build_pdf_report(
    req: LinkCalculationRequest, res: LinkCalculationResponse
) -> bytes:
    """Gera relatório técnico completo em PDF com veredito, entradas, perdas, tabela crítica e perfil."""
    png_bytes = render_profile_png(req, res)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="Relatório de Viabilidade de Enlace RF",
    )

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle(
        "TitleCustom",
        parent=styles["Heading1"],
        fontSize=15,
        leading=19,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    h2 = ParagraphStyle(
        "SectionCustom",
        parent=styles["Heading2"],
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#0f172a"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body = ParagraphStyle(
        "BodyCustom",
        parent=styles["BodyText"],
        fontSize=8.8,
        leading=12.2,
        textColor=colors.HexColor("#334155"),
    )
    meta = ParagraphStyle(
        "MetaCustom",
        parent=styles["BodyText"],
        fontSize=8,
        textColor=colors.HexColor("#64748b"),
        spaceAfter=8,
    )

    story = []
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    story.append(Paragraph("Relatório Técnico de Viabilidade de Enlace Ponto-a-Ponto (RF)", h1))
    story.append(
        Paragraph(
            f"Gerado em {now_str} | Fonte de elevação: {res.elevation_source} | "
            f"Distância geodésica: {res.distance_km:.3f} km | Azimute A→B: {res.azimuth_ab_deg:.1f}° / B→A: {res.azimuth_ba_deg:.1f}°",
            meta,
        )
    )

    # Banner de veredito
    verdict_bg = colors.HexColor("#dcfce7") if res.status == "APROVADO" else colors.HexColor("#fee2e2")
    verdict_fg = colors.HexColor("#166534") if res.status == "APROVADO" else colors.HexColor("#991b1b")
    verdict_tbl = Table(
        [
            [
                Paragraph(
                    f"<b>{res.verdict_label}</b>",
                    ParagraphStyle("V", parent=body, fontSize=11, textColor=verdict_fg),
                ),
                Paragraph(
                    f"Rx estimado: <b>{res.budget.rx_level_dbm:.2f} dBm</b> | "
                    f"Margem obtida: <b>{res.budget.fade_margin_obtained_db:.2f} dB</b> "
                    f"(meta {res.budget.fade_margin_target_db:.1f} dB)",
                    ParagraphStyle("V2", parent=body, fontSize=8.8, textColor=verdict_fg),
                ),
            ]
        ],
        colWidths=[76 * mm, 102 * mm],
    )
    verdict_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), verdict_bg),
                ("BOX", (0, 0), (-1, -1), 0.75, verdict_fg),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(verdict_tbl)
    story.append(Spacer(1, 5))

    for reason in res.reasons:
        story.append(Paragraph(f"• {reason}", body))

    # Gráfico do perfil
    story.append(Paragraph("1. Perfil Topográfico, 1ª Zona de Fresnel e Obstáculos", h2))
    img = Image(io.BytesIO(png_bytes), width=178 * mm, height=74 * mm)
    story.append(img)

    # Parâmetros de entrada (Pontos A e B + Rádio)
    story.append(Paragraph("2. Parâmetros de Entrada do Enlace", h2))
    input_rows = [
        ["Parâmetro", "Ponto A", "Ponto B"],
        ["Identificação", req.site_a.name, req.site_b.name],
        [
            "Coordenadas (Lat, Lon)",
            f"{req.site_a.lat:.6f}, {req.site_a.lon:.6f}",
            f"{req.site_b.lat:.6f}, {req.site_b.lon:.6f}",
        ],
        [
            "Altitude do terreno / Torre (AGL)",
            f"{res.profile[0].terrain_m:.1f} m / {req.site_a.tower_height_m:.1f} m",
            f"{res.profile[-1].terrain_m:.1f} m / {req.site_b.tower_height_m:.1f} m",
        ],
        [
            "Cota total da antena",
            f"{res.site_a_total_height_m:.1f} m",
            f"{res.site_b_total_height_m:.1f} m",
        ],
        [
            "Antena / Ganho",
            f"{req.radio.antenna_a_name} ({req.radio.antenna_a_gain_dbi:.1f} dBi)",
            f"{req.radio.antenna_b_name} ({req.radio.antenna_b_gain_dbi:.1f} dBi)",
        ],
        [
            "Perdas de linha/conectores",
            f"{req.radio.cable_loss_a_db:.2f} dB",
            f"{req.radio.cable_loss_b_db:.2f} dB",
        ],
        [
            "Frequência / Fator k / Critério F1",
            f"{req.radio.frequency_mhz:.1f} MHz | k = {req.radio.k_factor:.3f}",
            f"Desobstrução alvo: {req.radio.fresnel_clearance_pct:.0f}% da 1ª Zona",
        ],
    ]
    t_in = Table(input_rows, colWidths=[56 * mm, 61 * mm, 61 * mm])
    t_in.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(t_in)

    # Resumo de perdas e Link Budget
    story.append(Paragraph("3. Balanço de Potência e Resumo de Perdas (Link Budget)", h2))
    b = res.budget
    budget_rows = [
        ["Componente", "Valor", "Observação"],
        ["Potência de Transmissão (Tx)", f"{b.tx_power_dbm:.2f} dBm", f"{b.tx_power_w:.4f} W"],
        ["Perda em cabos/conectores (A)", f"-{b.cable_loss_a_db:.2f} dB", "Lado transmissor"],
        ["Ganho da Antena A", f"+{b.antenna_a_gain_dbi:.2f} dBi", req.radio.antenna_a_name],
        ["EIRP Calculada", f"{b.eirp_dbm:.2f} dBm", "Potência efetiva isotrópica radiada"],
        ["Perda no Espaço Livre (FSPL)", f"-{b.fspl_db:.2f} dB", f"{res.distance_km:.2f} km @ {req.radio.frequency_mhz:.1f} MHz"],
        ["Perda por Difração (ITU-R P.526)", f"-{b.diffraction_loss_db:.2f} dB", "Terreno e obstáculos rígidos"],
        ["Perda por Vegetação/Floresta", f"-{b.vegetation_loss_db:.2f} dB", "Modelo ITU-R P.833"],
        ["Perda por Clutter/Edificações e Outros", f"-{(b.building_clutter_loss_db + b.other_obstacle_loss_db):.2f} dB", "Atenuações adicionais configuradas"],
        ["Perda Total do Caminho", f"-{b.total_path_loss_db:.2f} dB", "Soma das perdas de propagação"],
        ["Ganho da Antena B", f"+{b.antenna_b_gain_dbi:.2f} dBi", req.radio.antenna_b_name],
        ["Perda em cabos/conectores (B)", f"-{b.cable_loss_b_db:.2f} dB", "Lado receptor"],
        ["Nível de Sinal Recebido (Rx Lev)", f"{b.rx_level_dbm:.2f} dBm", f"Sensibilidade Rx: {b.rx_sensitivity_dbm:.2f} dBm"],
        ["Margem de Desvanecimento Obtida", f"{b.fade_margin_obtained_db:.2f} dB", f"Meta: {b.fade_margin_target_db:.2f} dB (Delta: {b.margin_delta_db:+.2f} dB)"],
    ]
    t_bud = Table(budget_rows, colWidths=[68 * mm, 36 * mm, 74 * mm])
    t_bud.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, -2), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), verdict_bg),
                ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(t_bud)

    # Tabela de pontos críticos
    story.append(Paragraph("4. Tabela de Pontos Críticos e Obstáculos", h2))
    cp_rows = [
        ["Ponto / Obstáculo", "Tipo", "Dist (km)", "Terreno (m)", "Obst. (m)", "F1 (m)", "Folga (m / %)", "Perda (dB)"]
    ]
    for cp in res.critical_points[:15]:
        cp_rows.append(
            [
                cp.label,
                cp.kind,
                f"{cp.distance_km:.2f}",
                f"{cp.terrain_m:.1f}",
                f"{cp.obstacle_height_m:.1f}",
                f"{cp.fresnel_r1_m:.1f}",
                f"{cp.clearance_m:+.1f} m ({cp.clearance_pct:.0f}%)",
                f"{cp.associated_loss_db:.2f}",
            ]
        )
    t_cp = Table(
        cp_rows,
        colWidths=[40 * mm, 18 * mm, 18 * mm, 20 * mm, 18 * mm, 16 * mm, 29 * mm, 19 * mm],
    )
    t_cp.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_cp)

    doc.build(story)
    return buf.getvalue()
