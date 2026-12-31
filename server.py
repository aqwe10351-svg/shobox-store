import http.server
import json
import os

DB_FILE = "db.json"
DEFAULT_DB = {
    "settings": {
        "storeName": "شوبوكس",
        "heroTitle": "تسوق أكثر وبسعر أقل",
        "barColor": "#d32f2f",
        "autoEnabled": True,
        "autoText": "أهلاً بك في شوبوكس! تم استلام طلبك وسنرد عليك قريباً."
    },
    "products": [
        {"id": 1, "name": "بطاقة بلايستيشن 10 دولار", "price": 3.500, "stock": 10},
        {"id": 2, "name": "بطاقة بلايستيشن 20 دولار", "price": 7.500, "stock": 10},
        {"id": 3, "name": "بطاقة إكس بوكس لايف 15 دولار", "price": 6.500, "stock": 10},
        {"id": 4, "name": "بطاقة إكس بوكس لايف 25 دولار", "price": 10.900, "stock": 10}
    ],
    "discounts": [],
    "orders": [],
    "messages": []
}

def load_db():
    if not os.path.exists(DB_FILE):
        save_db(DEFAULT_DB)
        return DEFAULT_DB
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return DEFAULT_DB
        data.setdefault("settings", DEFAULT_DB["settings"])
        data.setdefault("products", DEFAULT_DB["products"])
        data.setdefault("discounts", [])
        data.setdefault("orders", [])
        data.setdefault("messages", [])
        return data
    except Exception:
        return DEFAULT_DB

def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/db":
            data = json.dumps(load_db(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

    def do_POST(self):
        if self.path == "/api/db":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8")
                body = json.loads(raw)
                save_db(body)
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            except Exception as e:
                self.send_response(400)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode("utf-8"))
            return
        self.send_response(404)
        self.end_headers()

if __name__ == "__main__":
    load_db()
    port = int(os.environ.get("PORT", "8090"))
    print(f"نسخة العميل: http://localhost:{port}/customer.html")
    print(f"لوحة الإدارة: http://localhost:{port}/admin.html")
    http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
