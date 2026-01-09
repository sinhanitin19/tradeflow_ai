from __future__ import annotations

import os
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from tradeflow_ai.core.settings import Settings
from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter


def _project_root() -> Path:
    # tradeflow_ai/core/settings.py uses parents[2] as root; keep consistent
    return Path(__file__).resolve().parents[2]


def _env_path() -> Path:
    return _project_root() / ".env"


def _upsert_env_var(path: Path, key: str, value: str) -> None:
    """
    Insert or replace KEY=VALUE in .env file.
    Preserves other lines/comments.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    lines = []
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()

    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    replaced = False
    new_lines = []

    for line in lines:
        if pattern.match(line):
            new_lines.append(f"{key}={value}")
            replaced = True
        else:
            new_lines.append(line)

    if not replaced:
        # Add at end
        if new_lines and new_lines[-1].strip() != "":
            new_lines.append("")
        new_lines.append(f"{key}={value}")

    path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


class CallbackHandler(BaseHTTPRequestHandler):
    # Shared across handler instances
    adapter: ZerodhaKiteAdapter | None = None

    def log_message(self, fmt: str, *args) -> None:
        # silence default http server logs
        return

    def do_GET(self):
        qs = parse_qs(urlparse(self.path).query)
        request_token = (qs.get("request_token") or [""])[0]
        status = (qs.get("status") or [""])[0]

        if not request_token or status.lower() not in ("success", ""):
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Missing/invalid request_token or status. Login may have failed.")
            return

        assert self.adapter is not None, "Adapter not initialized"

        try:
            session = self.adapter.generate_session(request_token)
            token = session.access_token

            # Write token to .env
            p = _env_path()
            _upsert_env_var(p, "ZERODHA_ACCESS_TOKEN", token)

            msg = (
                "✅ Zerodha access token refreshed and saved to .env\n\n"
                f"File: {p}\n"
                "You can close this tab.\n"
            )

            self.send_response(200)
            self.end_headers()
            self.wfile.write(msg.encode("utf-8"))

        except Exception as e:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(f"Token refresh failed: {e}".encode("utf-8"))

        finally:
            # Stop server after handling one request
            raise SystemExit(0)


def main():
    settings = Settings()

    # Sanity checks
    if not settings.zerodha_api_key or not settings.zerodha_api_secret:
        raise RuntimeError("Missing ZERODHA_API_KEY or ZERODHA_API_SECRET in .env")

    adapter = ZerodhaKiteAdapter(settings)

    CallbackHandler.adapter = adapter

    host = "127.0.0.1"
    port = 8000

    print("\nStarting Zerodha token refresh server...")
    print(f"Callback server: http://{host}:{port}/zerodha/callback")
    print("Make sure Zerodha Redirect URL is set to:")
    print("  http://127.0.0.1:8000/zerodha/callback\n")

    login_url = adapter.login_url()
    print("Opening browser for login:\n", login_url, "\n")
    webbrowser.open(login_url)

    httpd = HTTPServer((host, port), CallbackHandler)

    try:
        httpd.serve_forever()
    except SystemExit:
        pass
    finally:
        httpd.server_close()

    print("✅ Token refreshed and written to .env. You can now run your scripts.")


if __name__ == "__main__":
    main()
