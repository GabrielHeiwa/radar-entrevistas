"""Manda quem abrir a porta antiga (8787) para o Radar na porta nova (8788).

Uso: python scripts/redirecionar_porta_antiga.py [porta_antiga] [porta_nova]
Responde 307 para qualquer caminho, mantendo o caminho e a busca da URL.
"""

import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANTIGA = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
NOVA = int(sys.argv[2]) if len(sys.argv) > 2 else 8788


class Redireciona(BaseHTTPRequestHandler):
    def _mandar(self) -> None:
        self.send_response(307)
        self.send_header("Location", f"http://localhost:{NOVA}{self.path}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = _mandar

    def log_message(self, *args) -> None:  # sem log a cada pedido
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", ANTIGA), Redireciona).serve_forever()
