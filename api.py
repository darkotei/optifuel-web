import math
import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="OptiFuel API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CerereCalcul(BaseModel):
    plecare: str
    sosire: str
    masa_kg: float
    incarcare_kg: float = 0.0
    consum_mixt_declarat: float
    pret_combustibil: float
    scenariu: str = "B"  # "A" = varf, "B" = normal, "C" = nocturn
    eta_tr: float = 0.89
    cx: float = 0.30
    arie_frontala: float = 2.2


def geocode_nominatim(adresa: str):
    url = "https://nominatim.openstreetmap.org/search"
    params = {"q": adresa, "format": "json", "limit": 1}
    headers = {"User-Agent": "OptiFuelApp/1.0"}
    r = requests.get(url, params=params, headers=headers, timeout=10)
    data = r.json()
    if not data:
        return None
    return float(data[0]["lat"]), float(data[0]["lon"])


def obtine_ruta_osrm(lat1: float, lon1: float, lat2: float, lon2: float):
    url = f"https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}"
    params = {"overview": "full", "geometries": "geojson"}
    r = requests.get(url, params=params, timeout=10)
    data = r.json()
    if data.get("code") != "Ok":
        return None
    ruta = data["routes"][0]
    return ruta["distance"] / 1000.0, ruta["duration"] / 60.0, ruta["geometry"]["coordinates"]


def calculeaza_consum_fizic(distanta_km: float, durata_min: float, req: CerereCalcul):
    multiplicatori = {"A": 2.2, "B": 1.0, "C": 0.85}
    factor_trafic = multiplicatori.get(req.scenariu.upper(), 1.0)
    durata_ajustata_min = durata_min * factor_trafic

    viteza_kmh = distanta_km / (durata_ajustata_min / 60.0) if durata_ajustata_min > 0 else 50.0
    v = viteza_kmh / 3.6

    m = req.masa_kg + req.incarcare_kg
    rho = 1.225
    g = 9.81
    f = 0.018
    alpha = 0.0

    f_rulare = m * g * f * math.cos(alpha)
    f_aer = 0.5 * rho * req.cx * req.arie_frontala * (v ** 2)
    f_panta = m * g * math.sin(alpha)
    f_total = f_rulare + f_aer + f_panta

    putere_w = (f_total * v) / req.eta_tr
    timp_ore = durata_ajustata_min / 60.0
    energie_kwh = (putere_w * timp_ore) / 1000.0

    consum_teoretic_l = energie_kwh / (9.7 * 0.32)
    consum_declarat_l = (distanta_km / 100.0) * req.consum_mixt_declarat

    factor_oprire = {"A": 1.35, "B": 1.0, "C": 0.92}.get(req.scenariu.upper(), 1.0)
    consum_total_l = ((consum_teoretic_l * 0.5) + (consum_declarat_l * 0.5)) * factor_oprire
    consum_mediu_100 = (consum_total_l / distanta_km) * 100.0 if distanta_km > 0 else 0.0
    cost_total = consum_total_l * req.pret_combustibil

    return {
        "distanta_km": round(distanta_km, 2),
        "durata_min": round(durata_ajustata_min, 1),
        "consum_total_l": round(consum_total_l, 2),
        "consum_mediu_100": round(consum_mediu_100, 2),
        "cost_total_ron": round(cost_total, 2),
    }


@app.get("/")
def home():
    return {"status": "OptiFuel API funcționează!"}


@app.post("/calculeaza")
def calculeaza(req: CerereCalcul):
    start = geocode_nominatim(req.plecare)
    end = geocode_nominatim(req.sosire)
    if not start or not end:
        raise HTTPException(status_code=404, detail="Nu am putut găsi una dintre adrese.")

    ruta = obtine_ruta_osrm(start[0], start[1], end[0], end[1])
    if not ruta:
        raise HTTPException(status_code=500, detail="Nu am putut calcula ruta cu OSRM.")

    distanta_km, durata_min, coordonate = ruta
    rezultat = calculeaza_consum_fizic(distanta_km, durata_min, req)

    return {
        **rezultat,
        "start": [start[0], start[1]],
        "end": [end[0], end[1]],
        "traseu": [[lat, lon] for lon, lat in coordonate],
    }
