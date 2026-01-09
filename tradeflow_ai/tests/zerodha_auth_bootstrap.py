from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

from tradeflow_ai.core.settings import Settings
from tradeflow_ai.brokers.zerodha.adapter import ZerodhaKiteAdapter


class ZerodhaCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = parse_qs(urlparse(self.path).query)
        request_token = query.get("request_token", [None])[0]

        if not request_token:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Missing request_token")
            return

        settings = Settings()
        adapter = ZerodhaKiteAdapter(settings)

        session = adapter.generate_session(request_token)

        msg = (
            "Zerodha login successful!\n\n"
            "Put this line in your .env file:\n\n"
            f"ZERODHA_ACCESS_TOKEN={session.access_token}\n"
        )

        self.send_response(200)
        self.end_headers()
        self.wfile.write(msg.encode("utf-8"))


def main():
    settings = Settings()
    adapter = ZerodhaKiteAdapter(settings)

    print("\nSTEP 1: Open this URL in your browser and login:\n")
    print(adapter.login_url())
    print("\nSTEP 2: After login, Zerodha will redirect to localhost.\n"
          "This server will capture the token automatically.\n")

    server = HTTPServer(("127.0.0.1", 8000), ZerodhaCallbackHandler)
    print("Listening on http://127.0.0.1:8000 ...")
    server.serve_forever()


if __name__ == "__main__":
    main()
