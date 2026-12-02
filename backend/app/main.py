"""Aplicação FastAPI leve para cálculo de enlace de rádio ponto-a-ponto."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .antennas import AntennaCatalogStore, parse_antennas_file
from .config import BASE_DIR, MAX_UPLOAD_BYTES
from .elevation import ElevationCache, get_elevations
from .models import AntennaSpec, LinkCalculationRequest, LinkCalculationResponse
from .pdf_report import build_pdf_report, render_profile_png
from .rf_engine import calculate_radio_link, interpolate_great_circle

app = FastAPI(
    title="Radio Link Planner API",
    version="1.0.0",
    description="Cálculo e verificação de viabilidade de enlace de rádio ponto-a-ponto.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

antenna_store = AntennaCatalogStore()
elevation_cache = ElevationCache()
FRONTEND_DIR = BASE_DIR / "frontend"


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/elevation/point")
async def elevation_point(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
) -> dict:
    elevs, source, warning = await get_elevations([(lat, lon)], cache=elevation_cache)
    return {
        "lat": lat,
        "lon": lon,
        "elevation_m": round(elevs[0], 2),
        "source": source,
        "warning": warning,
    }


@app.get("/api/antennas", response_model=list[AntennaSpec])
async def list_antennas() -> list[AntennaSpec]:
    return antenna_store.list_all()


@app.post("/api/antennas/upload")
async def upload_antennas(file: UploadFile = File(...)) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Nome de arquivo ausente.")
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Arquivo excede o limite de {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    parsed, errors = parse_antennas_file(file.filename, raw)
    if errors and not parsed:
        raise HTTPException(status_code=422, detail={"errors": errors})

    antenna_store.add_many(parsed)
    return {
        "imported_count": len(parsed),
        "imported": [a.model_dump() if hasattr(a, "model_dump") else a.dict() for a in parsed],
        "warnings": errors,
        "catalog": [a.model_dump() if hasattr(a, "model_dump") else a.dict() for a in antenna_store.list_all()],
    }


async def _run_link_calc(req: LinkCalculationRequest) -> LinkCalculationResponse:
    coords = interpolate_great_circle(
        req.site_a.lat,
        req.site_a.lon,
        req.site_b.lat,
        req.site_b.lon,
        req.profile_samples,
    )
    if req.custom_elevations_m and len(req.custom_elevations_m) == len(coords):
        elevs = req.custom_elevations_m
        source = "Perfil fornecido pelo cliente"
        warning = None
    else:
        elevs, source, warning = await get_elevations(coords, cache=elevation_cache)

    try:
        return calculate_radio_link(req, coords, elevs, source, warning)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/link/calculate", response_model=LinkCalculationResponse)
async def calculate_link(req: LinkCalculationRequest) -> LinkCalculationResponse:
    return await _run_link_calc(req)


@app.post("/api/link/profile.png")
async def export_profile_png(req: LinkCalculationRequest) -> Response:
    res = await _run_link_calc(req)
    png_bytes = render_profile_png(req, res)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": 'attachment; filename="perfil_enlace_rf.png"'},
    )


@app.post("/api/link/report.pdf")
async def export_report_pdf(req: LinkCalculationRequest) -> Response:
    res = await _run_link_calc(req)
    pdf_bytes = build_pdf_report(req, res)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="relatorio_enlace_rf.pdf"'},
    )


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    async def serve_index() -> FileResponse:
        return FileResponse(str(FRONTEND_DIR / "index.html"))
