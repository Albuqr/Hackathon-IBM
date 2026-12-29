"""Malha territorial do IBGE: 5.570 municípios + 27 UFs (FR-021).

`dados/malha.json` vem de temp/mapa-brasil (IBGE, malha municipal "mínima" e Censo 2022).
Localiza um ponto no município por ponto-no-polígono, com índice em baldes de 1°.

A malha mínima do IBGE corta o litoral. Para ponto de pessoa (perfil, abrigo, centro), um ponto até 5 km fora dela fica
no município mais perto; evento de fonte continua estrito (FR-020).
"""
import json
import math
import os
from functools import lru_cache

ARQUIVO = os.path.join(os.path.dirname(__file__), "dados", "malha.json")
KM_COSTA = 5  # tolerância para ponto de pessoa fora da malha mínima (litoral cortado)
KM_POR_GRAU = 111.32


def _aneis(geom):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return polys


def _dentro_anel(lon, lat, anel):
    c = False
    j = len(anel) - 1
    for i in range(len(anel)):
        xi, yi = anel[i]
        xj, yj = anel[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def _dentro(lon, lat, polys):
    return any(_dentro_anel(lon, lat, p[0]) and not any(_dentro_anel(lon, lat, h) for h in p[1:]) for p in polys)


def _centroide(polys):
    """Centro de área (fórmula do laço) dos anéis externos, em (lat, lon). A média dos vértices erraria até ~15 km
    nos municípios compridos do litoral do RS (ADR 0011)."""
    area = cx = cy = 0.0
    for p in polys:
        anel = p[0]
        for (x0, y0), (x1, y1) in zip(anel, anel[1:]):
            c = x0 * y1 - x1 * y0
            area, cx, cy = area + c, cx + (x0 + x1) * c, cy + (y0 + y1) * c
    area /= 2
    return cy / (6 * area), cx / (6 * area)


def _distancia_ao_contorno_km(lat, lon, polys):
    """Menor distância do ponto aos anéis, em km, numa aproximação equirretangular em torno do ponto
    (x vezes cos(lat), 1° = 111,32 km): basta para distâncias de poucos km."""
    kx, ky = KM_POR_GRAU * math.cos(math.radians(lat)), KM_POR_GRAU
    melhor = math.inf
    for p in polys:
        for anel in p:
            for (xa, ya), (xb, yb) in zip(anel, anel[1:]):
                ax, ay, bx, by = (xa - lon) * kx, (ya - lat) * ky, (xb - lon) * kx, (yb - lat) * ky
                dx, dy = bx - ax, by - ay
                t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
                melhor = min(melhor, math.hypot(ax + t * dx, ay + t * dy))
    return melhor


def _caixa(polys):
    pts = [pt for p in polys for pt in p[0]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


class Malha:
    def __init__(self, dados: dict):
        self.dados = dados
        self.municipios = {}
        self._polys: dict[int, list] = {}
        self._feicoes: dict[int, dict] = {}
        self._centros: dict[int, tuple[float, float]] = {}
        self._caixas: list[tuple[dict, tuple]] = []
        self._baldes: dict[tuple[int, int], list] = {}
        for f in dados["geojson"]["features"]:
            p = f["properties"]
            polys = _aneis(f["geometry"])
            caixa = _caixa(polys)
            item = (p["id"], polys, caixa)
            self.municipios[p["id"]] = p
            self._polys[p["id"]] = polys
            self._feicoes[p["id"]] = f
            self._caixas.append((f, caixa))
            for x in range(math.floor(caixa[0]), math.floor(caixa[2]) + 1):
                for y in range(math.floor(caixa[1]), math.floor(caixa[3]) + 1):
                    self._baldes.setdefault((x, y), []).append(item)
        self._caixas_uf = [(f, _caixa(_aneis(f["geometry"]))) for f in dados["estados"]["features"]]

    def municipio_em(self, lat: float, lon: float, tolerancia_km: float = 0):
        """Código IBGE do município que contém o ponto, ou None (fora do Brasil). Sem tolerância é estrito: é o que a
        coleta e os sismos usam, para evento de fora não virar crise brasileira (FR-020). A malha mínima do IBGE corta o
        litoral: para ponto de pessoa (perfil, abrigo, centro), passe tolerancia_km=KM_COSTA, e um ponto até 5 km fora
        dela fica no município mais perto."""
        for cod, polys, (x0, y0, x1, y1) in self._baldes.get((math.floor(lon), math.floor(lat)), []):
            if x0 <= lon <= x1 and y0 <= lat <= y1 and _dentro(lon, lat, polys):
                return cod
        return self.municipio_perto(lat, lon, tolerancia_km) if tolerancia_km > 0 else None

    def municipio_perto(self, lat: float, lon: float, km: float):
        """O município cujo contorno fica mais perto do ponto, até `km`; empate vai para o centro de área mais perto.
        Procura nos baldes do ponto e nos 8 vizinhos (km pequeno cabe em 1°)."""
        dlat = km / KM_POR_GRAU
        dlon = km / (KM_POR_GRAU * max(math.cos(math.radians(lat)), 1e-6))
        vistos, achados = set(), []
        bx, by = math.floor(lon), math.floor(lat)
        for x in (bx - 1, bx, bx + 1):
            for y in (by - 1, by, by + 1):
                for cod, polys, (x0, y0, x1, y1) in self._baldes.get((x, y), []):
                    if cod in vistos:
                        continue
                    vistos.add(cod)
                    if x0 - dlon <= lon <= x1 + dlon and y0 - dlat <= lat <= y1 + dlat:
                        d = _distancia_ao_contorno_km(lat, lon, polys)
                        if d <= km:
                            achados.append((d, cod))
        if not achados:
            return None
        menor = min(d for d, _ in achados)
        empatados = [cod for d, cod in achados if d - menor < 1e-9]
        if len(empatados) == 1:
            return empatados[0]
        return min(empatados, key=lambda cod: math.dist(self.centro(cod), (lat, lon)))

    def no_brasil(self, lat: float, lon: float) -> bool:
        """O ponto de uma pessoa (perfil da voluntária e da ONG) está no Brasil. A malha mínima do IBGE corta o litoral:
        para ponto de pessoa, um ponto até 5 km fora dela fica no município mais perto; evento de fonte continua estrito
        (FR-020)."""
        return self.municipio_em(lat, lon, KM_COSTA) is not None

    def info(self, cod: int) -> dict | None:
        return self.municipios.get(cod)

    def centro(self, cod: int) -> tuple[float, float] | None:
        """(lat, lon) do centro de área do município, calculado uma vez; None se o código não existe."""
        if cod not in self._centros and cod in self._polys:
            self._centros[cod] = _centroide(self._polys[cod])
        return self._centros.get(cod)

    def feicao(self, cod: int) -> dict | None:
        """A feição GeoJSON do município, ou None."""
        return self._feicoes.get(cod)

    def caixa(self, cod: int) -> tuple[float, float, float, float]:
        """(oeste, sul, leste, norte) do município."""
        return _caixa(self._polys[cod])

    def na_caixa(self, sul: float, oeste: float, norte: float, leste: float, ufs: bool = False) -> dict:
        """GeoJSON dos municípios (ou, com ufs=True, das UFs) cuja caixa cruza a caixa dada
        (fundo de um mapa pequeno, sem baixar a malha toda)."""
        return {"type": "FeatureCollection", "features": [
            f for f, (x0, y0, x1, y1) in (self._caixas_uf if ufs else self._caixas)
            if x0 <= leste and x1 >= oeste and y0 <= norte and y1 >= sul]}


@lru_cache(maxsize=1)
def carregar() -> Malha:
    with open(ARQUIVO, encoding="utf-8") as fh:
        return Malha(json.load(fh))
