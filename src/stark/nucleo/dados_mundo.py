from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone
from typing import Any

# Base local: São Gonçalo do Amarante / Natal, RN
BASE_NOME = "Base RN (Natal/SGA)"
BASE_LAT = -5.7945
BASE_LON = -35.2110

USER_AGENT = "Stark-OlhoDeDeus/3.1 (Python urllib)"

URL_ISS = "https://api.wheretheiss.at/v1/satellites/25544"
URL_ASTROS = "http://api.open-notify.org/astros.json"
URL_SISMOS = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"
URL_EONET = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=25"
URL_VOOS = "https://opensky-network.org/api/states/all"
URL_CLIMA_BASE = (
    f"https://api.open-meteo.com/v1/forecast"
    f"?latitude={BASE_LAT}&longitude={BASE_LON}"
    f"&current=temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code"
    f"&timezone=America%2FFortaleza"
)

# Polilinhas simplificadas (lat, lon) em WGS84
CONTINENTES: list[list[tuple[float, float]]] = [
    # América do Sul
    [
        (12, -72), (10, -62), (5, -52), (0, -50), (-3, -40), (-5.8, -35.2),
        (-9, -35), (-13, -38.5), (-18, -39.5), (-23, -42), (-25, -48),
        (-33, -52), (-38, -57), (-42, -64), (-48, -66), (-54, -67),
        (-55, -70), (-46, -75), (-35, -72), (-18, -71), (-12, -77),
        (-5, -81), (2, -79), (8, -77), (12, -72),
    ],
    # América do Norte e Central
    [
        (8, -77), (10, -84), (16, -88), (21, -87), (19, -96), (26, -97),
        (29, -90), (25, -81), (32, -80), (38, -75), (42, -70), (47, -64),
        (52, -56), (60, -65), (65, -78), (69, -96), (70, -125), (71, -156),
        (65, -166), (59, -160), (58, -136), (48, -124), (38, -123),
        (32, -117), (23, -110), (16, -98), (10, -86), (8, -77),
    ],
    # Groenlândia
    [(60, -44), (65, -38), (72, -22), (81, -18), (82, -42), (76, -65), (68, -54), (60, -44)],
    # Europa
    [
        (36, -9), (43, -9), (43, -2), (48, -4), (51, 2), (54, 9), (58, 5),
        (64, 10), (70, 22), (68, 36), (60, 30), (55, 20), (46, 30), (42, 28),
        (38, 24), (40, 18), (44, 12), (43, 5), (37, -2), (36, -9),
    ],
    # Reino Unido
    [(50, -5), (54, -3), (58, -5), (58, -2), (53, 1), (51, 1), (50, -5)],
    # Islândia
    [(64, -23), (66, -22), (66, -14), (64, -15), (64, -23)],
    # África
    [
        (35, -6), (37, 10), (32, 15), (31, 32), (22, 37), (12, 44), (11, 51),
        (2, 45), (-6, 39), (-15, 40), (-25, 35), (-34, 25), (-34, 18),
        (-22, 14), (-12, 13), (-5, 12), (4, 9), (5, -4), (10, -15),
        (18, -16), (27, -13), (35, -6),
    ],
    # Madagascar
    [(-12, 49), (-17, 50), (-25, 47), (-25, 44), (-17, 44), (-12, 49)],
    # Ásia
    [
        (36, 27), (41, 29), (45, 40), (55, 60), (68, 70), (72, 105),
        (71, 140), (66, 175), (60, 164), (53, 141), (42, 131), (36, 129),
        (38, 120), (30, 122), (22, 114), (12, 109), (2, 103), (8, 98),
        (18, 95), (22, 90), (16, 80), (8, 77), (22, 69), (26, 56),
        (22, 59), (13, 45), (24, 37), (32, 35), (36, 27),
    ],
    # Japão
    [(31, 130), (35, 136), (39, 140), (44, 144), (42, 141), (35, 140), (31, 130)],
    # Indonésia (aprox.)
    [(-6, 105), (-8, 116), (-6, 122), (-3, 116), (-6, 105)],
    [(5, 96), (0, 104), (-5, 105)],
    # Austrália
    [
        (-12, 131), (-14, 142), (-20, 149), (-28, 153), (-37, 150),
        (-38, 141), (-33, 134), (-34, 115), (-22, 114), (-15, 124), (-12, 131),
    ],
    # Nova Zelândia
    [(-35, 173), (-41, 175), (-46, 167), (-42, 171), (-35, 173)],
    # Antártida
    [
        (-71, -180), (-73, -120), (-72, -60), (-71, 0),
        (-70, 60), (-68, 120), (-72, 180),
    ],
]

CIDADES: list[dict[str, Any]] = [
    {"id": "base:rn", "nome": BASE_NOME, "pais": "Brasil", "lat": BASE_LAT, "lon": BASE_LON, "tz": -3, "base": True},
    {"id": "cidade:sp", "nome": "São Paulo", "pais": "Brasil", "lat": -23.5505, "lon": -46.6333, "tz": -3, "base": False},
    {"id": "cidade:rj", "nome": "Rio de Janeiro", "pais": "Brasil", "lat": -22.9068, "lon": -43.1729, "tz": -3, "base": False},
    {"id": "cidade:bsb", "nome": "Brasília", "pais": "Brasil", "lat": -15.7939, "lon": -47.8828, "tz": -3, "base": False},
    {"id": "cidade:bue", "nome": "Buenos Aires", "pais": "Argentina", "lat": -34.6037, "lon": -58.3816, "tz": -3, "base": False},
    {"id": "cidade:nyc", "nome": "Nova York", "pais": "EUA", "lat": 40.7128, "lon": -74.0060, "tz": -5, "base": False},
    {"id": "cidade:lax", "nome": "Los Angeles", "pais": "EUA", "lat": 34.0522, "lon": -118.2437, "tz": -8, "base": False},
    {"id": "cidade:lon", "nome": "Londres", "pais": "Reino Unido", "lat": 51.5072, "lon": -0.1276, "tz": 0, "base": False},
    {"id": "cidade:par", "nome": "Paris", "pais": "França", "lat": 48.8566, "lon": 2.3522, "tz": 1, "base": False},
    {"id": "cidade:lis", "nome": "Lisboa", "pais": "Portugal", "lat": 38.7223, "lon": -9.1393, "tz": 0, "base": False},
    {"id": "cidade:cai", "nome": "Cairo", "pais": "Egito", "lat": 30.0444, "lon": 31.2357, "tz": 2, "base": False},
    {"id": "cidade:cpt", "nome": "Cidade do Cabo", "pais": "África do Sul", "lat": -33.9249, "lon": 18.4241, "tz": 2, "base": False},
    {"id": "cidade:dxb", "nome": "Dubai", "pais": "Emirados Árabes", "lat": 25.2048, "lon": 55.2708, "tz": 4, "base": False},
    {"id": "cidade:mow", "nome": "Moscou", "pais": "Rússia", "lat": 55.7558, "lon": 37.6173, "tz": 3, "base": False},
    {"id": "cidade:sin", "nome": "Singapura", "pais": "Singapura", "lat": 1.3521, "lon": 103.8198, "tz": 8, "base": False},
    {"id": "cidade:pek", "nome": "Pequim", "pais": "China", "lat": 39.9042, "lon": 116.4074, "tz": 8, "base": False},
    {"id": "cidade:tyo", "nome": "Tóquio", "pais": "Japão", "lat": 35.6762, "lon": 139.6503, "tz": 9, "base": False},
    {"id": "cidade:syd", "nome": "Sydney", "pais": "Austrália", "lat": -33.8688, "lon": 151.2093, "tz": 11, "base": False},
]

CODIGOS_WMO = {
    0: "Céu limpo",
    1: "Predominantemente limpo",
    2: "Parcialmente nublado",
    3: "Nublado",
    45: "Neblina",
    48: "Nevoeiro",
    51: "Garoa fraca",
    53: "Garoa moderada",
    55: "Garoa intensa",
    61: "Chuva fraca",
    63: "Chuva moderada",
    65: "Chuva forte",
    80: "Pancadas leves",
    81: "Pancadas moderadas",
    82: "Pancadas fortes",
    95: "Tempestade",
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return r * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def calcular_sol_utc(agora: datetime | None = None) -> tuple[float, float]:
    """Retorna (declinacao_solar_deg, longitude_subsolar_deg) aproximadas."""
    dt = agora or datetime.now(timezone.utc)
    doy = dt.timetuple().tm_yday
    decl = -23.44 * math.cos(math.tau * (doy + 10.0) / 365.25)
    hora_utc = dt.hour + dt.minute / 60.0 + dt.second / 3600.0
    sub_lon = (12.0 - hora_utc) * 15.0
    while sub_lon > 180.0:
        sub_lon -= 360.0
    while sub_lon < -180.0:
        sub_lon += 360.0
    return decl, sub_lon


def _dias_desde_j2000(dt: datetime) -> float:
    j2000 = datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc)
    return (dt - j2000).total_seconds() / 86400.0


def calcular_sistema_solar(agora: datetime | None = None) -> list[dict[str, Any]]:
    """Calcula posições orbitais aproximadas (modelo J2000) em escala holográfica."""
    dt = agora or datetime.now(timezone.utc)
    d = _dias_desde_j2000(dt)

    # Planetas heliocêntricos em escala visual ao redor do globo central
    corpos = [
        ("sol", "Sol", 0.0, 0.0, 290.0, 11.0, "#ffcf5c", "Estrela G2V", "1.392.700 km", "5.500 °C", "—", "1,00 UA"),
        ("mercurio", "Mercúrio", 252.25, 4.092334, 330.0, 3.8, "#b7bec9", "Planeta rochoso", "4.879 km", "-180 a 430 °C", "88 dias", "0,39 UA"),
        ("venus", "Vênus", 181.98, 1.602130, 368.0, 5.4, "#f0cfa0", "Planeta rochoso", "12.104 km", "465 °C", "225 dias", "0,72 UA"),
        ("marte", "Marte", 355.45, 0.524033, 412.0, 4.6, "#ff7b54", "Planeta rochoso", "6.779 km", "-63 °C (méd)", "687 dias", "1,52 UA"),
        ("jupiter", "Júpiter", 34.40, 0.083091, 466.0, 9.2, "#e0b084", "Gigante gasoso", "139.820 km", "-110 °C", "11,9 anos", "5,20 UA"),
        ("saturno", "Saturno", 49.94, 0.033459, 524.0, 8.0, "#e9d8a6", "Gigante gasoso", "116.460 km", "-140 °C", "29,5 anos", "9,58 UA"),
        ("urano", "Urano", 313.23, 0.011731, 578.0, 6.2, "#8be9fd", "Gigante gelado", "50.724 km", "-195 °C", "84 anos", "19,2 UA"),
        ("netuno", "Netuno", 304.88, 0.005981, 628.0, 6.0, "#5c8dff", "Gigante gelado", "49.244 km", "-200 °C", "165 anos", "30,1 UA"),
    ]

    _, sub_lon = calcular_sol_utc(dt)
    ang_sol = math.radians(sub_lon)
    resultado: list[dict[str, Any]] = []

    for cid, nome, l0, vel_d, r_orb, tam, cor, tipo, diam, temp, periodo, dist_sol in corpos:
        if cid == "sol":
            ang = ang_sol
            incl = 0.0
        else:
            ang = math.radians((l0 + vel_d * d) % 360.0)
            incl = math.sin(ang * 1.0) * 0.06
        resultado.append(
            {
                "id": f"planeta:{cid}",
                "nome": nome,
                "tipo": tipo,
                "angulo": ang,
                "r_orb": r_orb,
                "incl": incl,
                "tam": tam,
                "cor": cor,
                "diametro": diam,
                "temperatura": temp,
                "periodo": periodo,
                "dist_sol": dist_sol,
                "fonte": "MODELO ORBITAL",
            }
        )
    return resultado


def calcular_satelites_modelo(agora: datetime | None = None) -> list[dict[str, Any]]:
    """Referências orbitais em torno da Terra (claramente marcadas como modelo orbital)."""
    dt = agora or datetime.now(timezone.utc)
    t_seg = dt.timestamp()

    # Lua (período sideral 27.32 dias)
    ang_lua = math.radians(((218.32 + 13.176396 * _dias_desde_j2000(dt)) % 360.0))

    specs = [
        {
            "id": "sat:lua",
            "nome": "Lua",
            "categoria": "Satélite natural",
            "r_escala": 225.0,
            "alt_km": 384400.0,
            "vel_kmh": 3680.0,
            "incl_deg": 5.1,
            "lat": 5.1 * math.sin(ang_lua),
            "lon": ((math.degrees(ang_lua) + 180.0) % 360.0) - 180.0,
            "tam": 5.8,
            "cor": "#dce7f0",
            "periodo": "27,3 dias",
        },
        {
            "id": "sat:tiangong",
            "nome": "Estação Tiangong",
            "categoria": "Estação espacial",
            "r_escala": 129.0,
            "alt_km": 390.0,
            "vel_kmh": 27650.0,
            "incl_deg": 41.5,
            "lat": 41.5 * math.sin(t_seg / 5530.0 * math.tau + 1.1),
            "lon": (((t_seg / 5530.0) * 340.0 + 40.0) % 360.0) - 180.0,
            "tam": 3.4,
            "cor": "#6ef3ff",
            "periodo": "92 min",
        },
        {
            "id": "sat:hubble",
            "nome": "Telescópio Hubble",
            "categoria": "Observatório LEO",
            "r_escala": 133.0,
            "alt_km": 535.0,
            "vel_kmh": 27300.0,
            "incl_deg": 28.5,
            "lat": 28.5 * math.sin(t_seg / 5730.0 * math.tau + 3.2),
            "lon": (((t_seg / 5730.0) * 335.0 - 95.0) % 360.0) - 180.0,
            "tam": 3.1,
            "cor": "#a89bff",
            "periodo": "95 min",
        },
        {
            "id": "sat:jwst",
            "nome": "James Webb (L2)",
            "categoria": "Observatório L2",
            "r_escala": 258.0,
            "alt_km": 1500000.0,
            "vel_kmh": 1100.0,
            "incl_deg": 0.0,
            "lat": 0.0,
            "lon": (((calcular_sol_utc(dt)[1] + 180.0) + 180.0) % 360.0) - 180.0,
            "tam": 3.4,
            "cor": "#ffd166",
            "periodo": "L2 (antissolar)",
        },
    ]
    return specs


def _get_json(url: str, timeout: float = 8.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class GerenciadorDadosMundo:
    """Coleta feeds públicos em background sem bloquear a UI do Olho de Deus."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._parar = threading.Event()
        self._threads: list[threading.Thread] = []

        self._iss: dict[str, Any] | None = None
        self._rastro_iss: deque[tuple[float, float]] = deque(maxlen=42)
        self._astros: list[dict[str, str]] = []
        self._sismos: list[dict[str, Any]] = []
        self._eventos_eonet: list[dict[str, Any]] = []
        self._voos: list[dict[str, Any]] = []
        self._clima_base: dict[str, Any] | None = None

        self._status: dict[str, str] = {
            "iss": "AGUARDANDO",
            "astros": "AGUARDANDO",
            "sismos": "AGUARDANDO",
            "eonet": "AGUARDANDO",
            "voos": "AGUARDANDO",
            "clima": "AGUARDANDO",
        }
        self._ultima_atualizacao: dict[str, str] = {}
        self._ultimo_refresh_manual = 0.0

    def iniciar(self) -> None:
        if self._threads:
            return
        t_rapido = threading.Thread(target=self._loop_rapido, daemon=True, name="OlhoISS")
        t_lento = threading.Thread(target=self._loop_global, daemon=True, name="OlhoGlobal")
        self._threads = [t_rapido, t_lento]
        t_rapido.start()
        t_lento.start()

    def parar(self) -> None:
        self._parar.set()

    def forcar_atualizacao(self) -> bool:
        agora = time.monotonic()
        if agora - self._ultimo_refresh_manual < 12.0:
            return False
        self._ultimo_refresh_manual = agora
        threading.Thread(target=self._coletar_tudo_global, daemon=True).start()
        threading.Thread(target=self._atualizar_iss, daemon=True).start()
        return True

    def _marcar_status(self, chave: str, texto: str) -> None:
        with self._lock:
            self._status[chave] = texto
            if texto == "AO VIVO":
                self._ultima_atualizacao[chave] = datetime.now().strftime("%H:%M:%S")

    def _loop_rapido(self) -> None:
        while not self._parar.is_set():
            self._atualizar_iss()
            self._parar.wait(5.0)

    def _loop_global(self) -> None:
        self._coletar_tudo_global()
        ciclo = 0
        while not self._parar.wait(45.0):
            ciclo += 1
            # Voos atualizam a cada 90s para respeitar limites anônimos
            if ciclo % 2 == 0:
                self._atualizar_voos()
            if ciclo % 4 == 0:
                self._atualizar_sismos()
            if ciclo % 10 == 0:
                self._atualizar_eonet()
                self._atualizar_clima_base()
                self._atualizar_astros()

    def _coletar_tudo_global(self) -> None:
        for fn in (
            self._atualizar_clima_base,
            self._atualizar_sismos,
            self._atualizar_eonet,
            self._atualizar_astros,
            self._atualizar_voos,
        ):
            if self._parar.is_set():
                return
            fn()

    def _atualizar_iss(self) -> None:
        try:
            d = _get_json(URL_ISS, timeout=6.0)
            lat = float(d["latitude"])
            lon = float(d["longitude"])
            iss = {
                "lat": lat,
                "lon": lon,
                "alt_km": float(d.get("altitude", 0.0)),
                "vel_kmh": float(d.get("velocity", 0.0)),
                "visibilidade": str(d.get("visibility", "")),
                "footprint_km": float(d.get("footprint", 0.0)),
                "timestamp": int(d.get("timestamp", 0)),
                "dist_base_km": haversine_km(BASE_LAT, BASE_LON, lat, lon),
            }
            with self._lock:
                self._iss = iss
                if not self._rastro_iss or haversine_km(
                    self._rastro_iss[-1][0], self._rastro_iss[-1][1], lat, lon
                ) > 80.0:
                    self._rastro_iss.append((lat, lon))
            self._marcar_status("iss", "AO VIVO")
        except urllib.error.HTTPError as exc:
            self._marcar_status("iss", f"HTTP {exc.code}")
        except Exception:
            self._marcar_status("iss", "OFFLINE")

    def _atualizar_astros(self) -> None:
        try:
            d = _get_json(URL_ASTROS, timeout=6.0)
            pessoas = d.get("people") or []
            lista = [
                {"nome": str(p.get("name", "")), "nave": str(p.get("craft", ""))}
                for p in pessoas
                if isinstance(p, dict)
            ]
            with self._lock:
                self._astros = lista
            self._marcar_status("astros", "AO VIVO")
        except Exception:
            self._marcar_status("astros", "OFFLINE")

    def _atualizar_sismos(self) -> None:
        try:
            d = _get_json(URL_SISMOS, timeout=9.0)
            feats = d.get("features") or []
            itens: list[dict[str, Any]] = []
            for f in feats:
                geom = f.get("geometry") or {}
                coords = geom.get("coordinates") or []
                props = f.get("properties") or {}
                if len(coords) < 2:
                    continue
                mag = props.get("mag")
                if mag is None:
                    continue
                lon = float(coords[0])
                lat = float(coords[1])
                prof = float(coords[2]) if len(coords) >= 3 and coords[2] is not None else 0.0
                ms = props.get("time")
                hora = (
                    datetime.fromtimestamp(ms / 1000.0).strftime("%d/%m %H:%M")
                    if isinstance(ms, (int, float))
                    else "—"
                )
                itens.append(
                    {
                        "id": f"sismo:{f.get('id', f'{lat:.2f}_{lon:.2f}')}",
                        "mag": float(mag),
                        "local": str(props.get("place") or "Local não informado"),
                        "prof_km": prof,
                        "lat": lat,
                        "lon": lon,
                        "hora": hora,
                        "tsunami": bool(props.get("tsunami", 0)),
                        "dist_base_km": haversine_km(BASE_LAT, BASE_LON, lat, lon),
                    }
                )
            itens.sort(key=lambda x: x["mag"], reverse=True)
            with self._lock:
                self._sismos = itens[:60]
            self._marcar_status("sismos", "AO VIVO")
        except urllib.error.HTTPError as exc:
            self._marcar_status("sismos", f"HTTP {exc.code}")
        except Exception:
            self._marcar_status("sismos", "OFFLINE")

    def _atualizar_eonet(self) -> None:
        try:
            d = _get_json(URL_EONET, timeout=9.0)
            eventos = d.get("events") or []
            itens: list[dict[str, Any]] = []
            for ev in eventos:
                geoms = ev.get("geometry") or []
                if not geoms:
                    continue
                ult = geoms[-1]
                coords = ult.get("coordinates")
                if not isinstance(coords, list) or len(coords) < 2:
                    continue
                if isinstance(coords[0], list):
                    # Polígono simples: pega primeiro vértice
                    if not coords[0] or not isinstance(coords[0][0], (int, float)):
                        continue
                    lon, lat = float(coords[0][0]), float(coords[0][1])
                else:
                    lon, lat = float(coords[0]), float(coords[1])
                cats = ev.get("categories") or []
                cat_nome = str(cats[0].get("title", "Evento")) if cats else "Evento"
                itens.append(
                    {
                        "id": f"eonet:{ev.get('id', ev.get('title', 'x'))}",
                        "titulo": str(ev.get("title", "Evento natural")),
                        "categoria": cat_nome,
                        "data": str(ult.get("date", ""))[:16].replace("T", " "),
                        "lat": lat,
                        "lon": lon,
                        "dist_base_km": haversine_km(BASE_LAT, BASE_LON, lat, lon),
                    }
                )
            with self._lock:
                self._eventos_eonet = itens[:25]
            self._marcar_status("eonet", "AO VIVO")
        except urllib.error.HTTPError as exc:
            self._marcar_status("eonet", f"HTTP {exc.code}")
        except Exception:
            self._marcar_status("eonet", "OFFLINE")

    def _atualizar_voos(self) -> None:
        try:
            d = _get_json(URL_VOOS, timeout=10.0)
            states = d.get("states") or []
            no_ar: list[dict[str, Any]] = []
            for s in states:
                if not isinstance(s, list) or len(s) < 12:
                    continue
                lon = s[5]
                lat = s[6]
                no_chao = bool(s[8])
                if lat is None or lon is None or no_chao:
                    continue
                callsign = str(s[1] or s[0] or "VOO").strip()
                pais = str(s[2] or "—")
                vel_ms = float(s[9]) if s[9] is not None else 0.0
                alt_m = float(s[13] if len(s) > 13 and s[13] is not None else (s[7] or 0.0))
                rumo = float(s[10]) if s[10] is not None else 0.0
                v_rate = float(s[11]) if s[11] is not None else 0.0
                lat_f, lon_f = float(lat), float(lon)
                no_ar.append(
                    {
                        "id": f"voo:{s[0]}",
                        "icao": str(s[0] or ""),
                        "callsign": callsign or str(s[0]),
                        "pais": pais,
                        "lat": lat_f,
                        "lon": lon_f,
                        "alt_m": alt_m,
                        "vel_kmh": vel_ms * 3.6,
                        "rumo": rumo,
                        "razao_subida": v_rate,
                        "dist_base_km": haversine_km(BASE_LAT, BASE_LON, lat_f, lon_f),
                    }
                )

            # Prioriza voos próximos ao Brasil + amostra distribuída do mundo
            no_ar.sort(key=lambda x: x["dist_base_km"])
            proximos = no_ar[:45]
            resto = no_ar[45:]
            amostra_global: list[dict[str, Any]] = []
            if resto:
                passo = max(1, len(resto) // 95)
                amostra_global = resto[::passo][:95]

            with self._lock:
                self._voos = proximos + amostra_global
            self._marcar_status("voos", "AO VIVO")
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                self._marcar_status("voos", "LIMITE 429")
            else:
                self._marcar_status("voos", f"HTTP {exc.code}")
        except Exception:
            self._marcar_status("voos", "OFFLINE")

    def _atualizar_clima_base(self) -> None:
        try:
            d = _get_json(URL_CLIMA_BASE, timeout=7.0)
            cur = d.get("current") or {}
            cod = int(cur.get("weather_code", -1)) if cur.get("weather_code") is not None else -1
            clima = {
                "temp_c": cur.get("temperature_2m"),
                "umidade": cur.get("relative_humidity_2m"),
                "vento_kmh": cur.get("wind_speed_10m"),
                "condicao": CODIGOS_WMO.get(cod, f"Código {cod}"),
                "hora": str(cur.get("time", "")),
            }
            with self._lock:
                self._clima_base = clima
            self._marcar_status("clima", "AO VIVO")
        except Exception:
            self._marcar_status("clima", "OFFLINE")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "iss": dict(self._iss) if self._iss else None,
                "rastro_iss": list(self._rastro_iss),
                "astros": list(self._astros),
                "sismos": list(self._sismos),
                "eonet": list(self._eventos_eonet),
                "voos": list(self._voos),
                "clima_base": dict(self._clima_base) if self._clima_base else None,
                "status": dict(self._status),
                "ultima_atualizacao": dict(self._ultima_atualizacao),
            }