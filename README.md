# Radio Link Planner — Viabilidade de Enlace Ponto-a-Ponto (RF)

Aplicação leve e local (pronta para VPS Linux/Docker) para cálculo de viabilidade de enlaces de rádio ponto-a-ponto entre **Ponto A** e **Ponto B**, com mapa interativo gratuito, consulta automática de altitude com cache SQLite, 1ª Zona de Fresnel, curvatura terrestre (fator *k*), análise de obstáculos (`prédio`, `floresta`, `outro`), upload de antenas (CSV/JSON) e exportação de gráfico PNG e relatório PDF.

## Estrutura do Projeto

```text
radio-link-planner/
├── backend/app/
│   ├── config.py        # Variáveis de ambiente (sem caminhos hardcoded)
│   ├── models.py        # Schemas Pydantic de entrada e saída
│   ├── rf_engine.py     # Motor puro de RF, geodésica, Fresnel, difração e vegetação
│   ├── elevation.py     # Cliente Open-Meteo + Open-Elevation com cache SQLite e fallback
│   ├── antennas.py      # Catálogo pré-cadastrado + parser/validador CSV/JSON
│   ├── pdf_report.py    # Gráfico de perfil (Matplotlib) + relatório PDF (ReportLab)
│   └── main.py          # API FastAPI + servidor do frontend estático
├── frontend/
│   └── index.html       # Interface web responsiva (Leaflet + Canvas/Chart + jsPDF)
├── examples/
│   ├── antenas_exemplo.csv
│   └── antenas_exemplo.json
├── tests/
│   └── test_rf_engine.py
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Execução Local (Windows, Linux ou macOS)

1. Crie e ative um ambiente virtual Python 3.11+:

```bash
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate
```

2. Instale as dependências leves:

```bash
pip install -r requirements.txt
```

3. (Opcional) Copie `.env.example` para `.env` e ajuste porta ou provedor de elevação.

4. Inicie o servidor local:

```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

5. Acesse `http://127.0.0.1:8000` no navegador.

## Deploy em VPS Linux com Docker

```bash
cp .env.example .env
docker compose up -d --build
```

A aplicação ficará disponível na porta configurada em `RLP_PORT` (padrão `8000`), com o cache SQLite de elevação persistido no volume Docker `rlp_data`. Em produção, recomenda-se colocar um proxy reverso (Nginx ou Caddy) com TLS na frente da porta `8000`.

## Testes Automatizados

```bash
python -m unittest discover -s tests -v
```

## Premissas e Fórmulas de RF Implementadas

- **Distância e Azimute:** Fórmula geodésica de Haversine sobre esfera WGS-84 média ($R_e = 6371{,}0088\text{ km}$).
- **Curvatura da Terra (Fator $k$):** $h_{\text{bulge}}(d_1) = \frac{d_1 \cdot d_2}{2 \cdot k \cdot R_e} \times 1000\text{ [m]}$ (padrão $k = 1{,}333$).
- **1ª Zona de Fresnel:** $F_1 = \sqrt{\frac{\lambda \cdot d_1 \cdot d_2}{D}}$, com critério configurável (padrão 60%).
- **Perda no Espaço Livre (FSPL):** $\text{FSPL (dB)} = 32{,}45 + 20\log_{10}(D_{\text{km}}) + 20\log_{10}(f_{\text{MHz}})$.
- **Difração em Gume de Faca (ITU-R P.526):** $J(\nu) = 6{,}9 + 20\log_{10}(\sqrt{(\nu - 0{,}1)^2 + 1} + \nu - 0{,}1)$ para $\nu > -0{,}78$.
- **Obstáculos:**
  - `prédio`: difração ITU-R P.526 integral + perda de clutter/reflexão de borda configurável (padrão `+3 dB` quando invade a faixa crítica de Fresnel).
  - `floresta`: modelo de atenuação em vegetação ITU-R P.833 ponderado pela intrusão na 1ª Zona de Fresnel + parcela de difração sobre a copa.
  - `outro`: difração em gume de faca + margem extra opcional.
