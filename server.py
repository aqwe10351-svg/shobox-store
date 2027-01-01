import hmac
import hashlib
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE_DIR = Path(__file__).resolve().parent
DB_FILE = Path(os.environ.get("DB_FILE", BASE_DIR / "db.json"))
PORT = int(os.environ.get("PORT", "10000"))
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
MAX_BODY_BYTES = 1_048_576  # 1 MB

DEFAULT_DB = {
    "settings": {
        "storeName": "شوبوكس",
        "heroTitle": "تسوق أكثر وبسعر أقل",
        "heroSubtitle": "",
        "heroButtonText": "تسوق الآن",
        "heroBgColor": "#ffffff",
        "heroTextColor": "#222222",
        "heroBgImage": "",
        "barColor": "#d32f2f",
        "autoEnabled": False,
        "autoText": "",
        "adminPinHash": "",
    },
    "pages": [],
    "products": [],
    "discounts": [],
    "orders": [],
    "messages": [],
    "customers": [],
}


def hash_pin(pin: str) -> str:
    if not pin:
        return ""
    salt = os.urandom(16).hex()
    dk = hashlib.scrypt(pin.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1).hex()
    return f"scrypt${salt}${dk}"


def verify_pin(pin: str, stored: str) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    try:
        _, salt, expected = stored.split("$", 2)
        dk = hashlib.scrypt(pin.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1).hex()
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def normalize_oman_phone(raw: str):
    digits = re.sub(r"[^\d+]", "", str(raw or ""))
    if digits.startswith("+"):
        digits = digits[1:]
    if digits.startswith("00968"):
        digits = digits[5:]
    elif digits.startswith("968") and len(digits) == 11:
        digits = digits[3:]
    if not re.fullmatch(r"[792]\d{7}", digits):
        return None
    if re.fullmatch(r"(\d)\1{7}", digits) or digits in ("12345678", "87654321"):
        return None
    return "+968" + digits


def normalize_email(raw: str) -> str:
    return str(raw or "").strip().lower()


def normalize_name(raw: str) -> str:
    return re.sub(r"\s+", " ", str(raw or "").strip()).lower()


def is_valid_email(email: str) -> bool:
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]{2,}", email))


def load_db() -> dict:
    if not DB_FILE.exists():
        return json.loads(json.dumps(DEFAULT_DB))
    try:
        data = json.loads(DB_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return json.loads(json.dumps(DEFAULT_DB))
        merged = json.loads(json.dumps(DEFAULT_DB))
        merged.update({k: v for k, v in data.items() if k in merged})
        if isinstance(data.get("settings"), dict):
            merged["settings"].update(data["settings"])
        return merged
    except Exception:
        return json.loads(json.dumps(DEFAULT_DB))


def save_db(data: dict) -> None:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = DB_FILE.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_file.replace(DB_FILE)


def is_admin_request(headers) -> bool:
    if not ADMIN_TOKEN:
        return False
    token = headers.get("X-Admin-Token", "")
    return bool(token) and hmac.compare_digest(token, ADMIN_TOKEN)


def public_db_view(db: dict) -> dict:
    settings = dict(db.get("settings") or {})
    settings.pop("adminPin", None)
    settings["hasAdminPin"] = bool(settings.get("adminPinHash"))
    settings.pop("adminPinHash", None)
    return {
        "settings": settings,
        "pages": db.get("pages", []),
        "products": db.get("products", []),
        "discounts": db.get("discounts", []),
    }


def admin_db_view(db: dict) -> dict:
    settings = dict(db.get("settings") or {})
    settings.pop("adminPin", None)
    settings["hasAdminPin"] = bool(settings.get("adminPinHash"))
    settings.pop("adminPinHash", None)
    return {
        "settings": settings,
        "pages": db.get("pages", []),
        "products": db.get("products", []),
        "discounts": db.get("discounts", []),
        "orders": db.get("orders", []),
        "messages": db.get("messages", []),
        "customers": db.get("customers", []),
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return

    def _send_json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length <= 0 or length > MAX_BODY_BYTES:
            return None
        body = self.rfile.read(length)
        try:
            return json.loads(body.decode("utf-8"))
        except Exception:
            return None

    def _serve_file(self, filename: str, content_type: str) -> None:
        path = (BASE_DIR / filename).resolve()
        if path.parent != BASE_DIR.resolve() or not path.exists():
            self.send_response(404)
            self.end_headers()
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path in ("/", "/customer.html"):
            return self._serve_file("customer.html", "text/html; charset=utf-8")
        if path == "/admin.html":
            return self._serve_file("admin.html", "text/html; charset=utf-8")

        if path == "/api/db":
            db = load_db()
            if is_admin_request(self.headers):
                return self._send_json(200, admin_db_view(db))
            return self._send_json(200, public_db_view(db))

        if path == "/api/chat":
            chat_id = (qs.get("chatId") or [""])[0].strip()
            if not chat_id:
                return self._send_json(400, {"error": "chatId مطلوب"})
            db = load_db()
            msgs = [m for m in db.get("messages", []) if m.get("chatId") == chat_id]
            customer = next((c for c in db.get("customers", []) if c.get("chatId") == chat_id), None)
            safe_customer = None
            if customer:
                safe_customer = {
                    "name": customer.get("name", ""),
                    "phone": customer.get("phone", ""),
                    "email": customer.get("email", ""),
                }
            return self._send_json(200, {"messages": msgs, "customer": safe_customer})

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        payload = self._read_json()
        if not isinstance(payload, dict):
            return self._send_json(400, {"error": "طلب غير صالح"})

        db = load_db()

        if path == "/api/admin/login":
            pin = str(payload.get("pin") or "")
            stored = (db.get("settings") or {}).get("adminPinHash", "")
            if not ADMIN_TOKEN:
                return self._send_json(503, {"error": "لم يتم ضبط ADMIN_TOKEN على الخادم"})
            if not stored:
                return self._send_json(200, {"ok": True, "token": ADMIN_TOKEN})
            if verify_pin(pin, stored):
                return self._send_json(200, {"ok": True, "token": ADMIN_TOKEN})
            return self._send_json(401, {"error": "رمز الدخول غير صحيح"})

        if path == "/api/db":
            if not is_admin_request(self.headers):
                return self._send_json(401, {"error": "غير مصرح بالتعديل"})

            settings = db.get("settings") or {}
            incoming_settings = payload.get("settings") if isinstance(payload.get("settings"), dict) else {}
            new_pin = incoming_settings.get("adminPin")
            if isinstance(new_pin, str):
                settings["adminPinHash"] = hash_pin(new_pin) if new_pin else ""
            incoming_settings.pop("adminPin", None)
            incoming_settings.pop("adminPinHash", None)
            incoming_settings.pop("hasAdminPin", None)
            settings.update(incoming_settings)

            db["settings"] = settings
            for key in ("pages", "products", "discounts", "orders", "messages", "customers"):
                if isinstance(payload.get(key), list):
                    db[key] = payload[key]
            save_db(db)
            return self._send_json(200, admin_db_view(db))

        if path == "/api/chat":
            chat_id = str(payload.get("chatId") or "").strip()
            text = str(payload.get("text") or "").strip()
            if not chat_id or not text:
                return self._send_json(400, {"error": "البيانات ناقصة"})
            db.setdefault("messages", []).append({"chatId": chat_id, "sender": "customer", "text": text[:1000]})
            save_db(db)
            return self._send_json(200, {"ok": True})

        if path == "/api/order":
            chat_id = str(payload.get("chatId") or "").strip()
            name = re.sub(r"\s+", " ", str(payload.get("name") or "").strip())
            phone = normalize_oman_phone(payload.get("phone") or "")
            email = normalize_email(payload.get("email") or "")
            items = payload.get("items") if isinstance(payload.get("items"), list) else []
            code = str(payload.get("discountCode") or "").strip().lower()

            if not chat_id or not name or not phone or not is_valid_email(email) or not items:
                return self._send_json(400, {"error": "أكمل السلة والبيانات بشكل صحيح"})

            name_norm = normalize_name(name)
            customers = db.setdefault("customers", [])
            owner = next((c for c in customers if c.get("chatId") == chat_id), None)

            for c in customers:
                if c.get("chatId") == chat_id:
                    continue
                if c.get("email") == email:
                    return self._send_json(409, {"error": "هذا البريد الإلكتروني مسجل مسبقاً لعميل آخر."})
                if c.get("phone") == phone:
                    return self._send_json(409, {"error": "رقم الهاتف هذا مسجل مسبقاً لعميل آخر."})
                if c.get("nameNorm") == name_norm:
                    return self._send_json(409, {"error": "هذا الاسم مسجل مسبقاً لعميل آخر."})

            if owner:
                if owner.get("email") and owner.get("email") != email:
                    return self._send_json(409, {"error": "يجب استخدام نفس البريد الإلكتروني المحفوظ من طلبك الأول."})
                if owner.get("phone") and owner.get("phone") != phone:
                    return self._send_json(409, {"error": "يجب استخدام نفس رقم الهاتف المحفوظ من طلبك الأول."})
                if owner.get("nameNorm") and owner.get("nameNorm") != name_norm:
                    return self._send_json(409, {"error": "يجب استخدام نفس الاسم المحفوظ من طلبك الأول."})

            products = db.get("products", [])
            subtotal = 0.0
            order_lines = []
            for item in items:
                pid = item.get("id")
                qty = int(item.get("qty") or 0)
                if qty <= 0:
                    continue
                prod = next((p for p in products if p.get("id") == pid), None)
                if not prod or int(prod.get("stock", 0)) < qty:
                    return self._send_json(400, {"error": "كمية غير متوفرة لبعض المنتجات"})
                price = float(prod.get("price", 0))
                subtotal += price * qty
                order_lines.append((prod, qty, price))

            if not order_lines:
                return self._send_json(400, {"error": "السلة فارغة"})

            discount = 0.0
            if code:
                disc_obj = next((d for d in db.get("discounts", []) if str(d.get("code", "")).lower() == code), None)
                if disc_obj:
                    discount = float(disc_obj.get("amount", 0))

            total = max(0.0, subtotal - discount)
            total_str = f"{total:.3f}"
            order_num = len(db.get("orders", [])) + 101

            if not owner:
                customers.append({"chatId": chat_id, "name": name, "nameNorm": name_norm, "phone": phone, "email": email})

            for prod, qty, _ in order_lines:
                prod["stock"] = max(0, int(prod.get("stock", 0)) - qty)

            db.setdefault("orders", []).append({
                "num": order_num,
                "chatId": chat_id,
                "name": name,
                "phone": phone,
                "email": email,
                "total": total_str,
                "status": "قيد التنفيذ",
            })

            summary = "\n".join(f"- {prod.get('name')} ×{qty}" for prod, qty, _ in order_lines)
            db.setdefault("messages", []).append({
                "chatId": chat_id,
                "sender": "customer",
                "text": f"طلب #{order_num} - {name} ({phone})\n{summary}\nالإجمالي: {total_str} ر.ع",
            })
            settings = db.get("settings") or {}
            if settings.get("autoEnabled") and settings.get("autoText"):
                db["messages"].append({"chatId": chat_id, "sender": "admin", "text": settings["autoText"]})

            save_db(db)
            return self._send_json(200, {"ok": True, "orderNum": order_num})

        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Serving shobox-store on port {PORT}")
    server.serve_forever()

         
