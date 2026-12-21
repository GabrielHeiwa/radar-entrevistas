"""Cliente HTTP com intervalo mínimo entre pedidos e nova tentativa em caso de bloqueio (429)."""
from __future__ import annotations

import threading
import time

import httpx

from . import config

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
CABECALHOS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

_trava = threading.Lock()
_ultimo: dict[str, float] = {}


class ErroRede(RuntimeError):
    pass


def _esperar_vez(dominio: str, intervalo: float) -> None:
    with _trava:
        agora = time.monotonic()
        espera = _ultimo.get(dominio, 0) + intervalo - agora
        if espera > 0:
            time.sleep(espera)
        _ultimo[dominio] = time.monotonic()


def baixar(url: str, *, params: dict | None = None, intervalo: float | None = None, tentativas: int = 4,
           cabecalhos: dict | None = None) -> str:
    dominio = httpx.URL(url).host
    if intervalo is None:
        intervalo = config.INTERVALO_LINKEDIN if "linkedin" in dominio else 1.0
    pausa = 4.0
    ultimo_status = None
    for _ in range(tentativas):
        _esperar_vez(dominio, intervalo)
        try:
            r = httpx.get(url, params=params, headers={**CABECALHOS, **(cabecalhos or {})}, timeout=25, follow_redirects=True)
        except httpx.HTTPError as e:
            ultimo_status = str(e)
            time.sleep(pausa)
            pausa *= 2
            continue
        if r.status_code == 200:
            return r.text
        ultimo_status = r.status_code
        if r.status_code in (429, 500, 502, 503, 999):
            time.sleep(pausa)
            pausa *= 2
            continue
        break
    raise ErroRede(f"Falha ao abrir {url} (resposta: {ultimo_status})")
