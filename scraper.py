import os
import re
import time
import urllib.parse
from datetime import datetime, timedelta
import requests
from playwright.sync_api import sync_playwright

WEBHOOK_URL = os.environ["APPS_SCRIPT_URL"]
API_SECRET = os.environ["API_SECRET"]

KEYWORDS = [
    "transporte",
    "carga",
    "fletes",
    "mudanza",
    "maquinaria",
    "excavadora",
    "retroexcavadora",
    "traslado",
    "fardos",
    "alfalfa",
    "minicargador",
    "pasto sintetico",
    "movimiento de tierra",
]

def formatear_fecha(iso_str):
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(iso_str)

def extraer_de_payload(data, kw, recolectados):
    if not isinstance(data, dict):
        return 0
    payload = data.get("payload")
    resultados = []

    if isinstance(payload, dict):
        resultados = (
            payload.get("resultados")
            or payload.get("results")
            or payload.get("items")
            or next((v for v in payload.values() if isinstance(v, list)), [])
        )
    elif isinstance(payload, list):
        resultados = payload
    elif isinstance(data.get("resultados"), list):
        resultados = data.get("resultados")

    count = 0
    for item in resultados:
        if not isinstance(item, dict):
            continue
        codigo = str(item.get("codigo") or item.get("id") or "").strip()
        if not codigo or codigo in recolectados:
            continue

        recolectados[codigo] = {
            "codigo": codigo,
            "nombre": item.get("nombre") or item.get("titulo") or "",
            "organismo": item.get("organismo") or item.get("comprador") or "Organismo Público",
            "region": (
                item.get("region")
                or item.get("nombre_region")
                or item.get("unidad")
                or "Nacional"
            ),
            "monto": (
                item.get("monto_disponible_CLP")
                or item.get("monto_disponible")
                or item.get("monto")
                or 0
            ),
            "cierre": formatear_fecha(item.get("fecha_cierre") or item.get("cierre")),
            "keyword": kw,
            "url": f"https://buscador.mercadopublico.cl/ficha?code={urllib.parse.quote(codigo)}",
        }
        count += 1
    return count

def main():
    hoy = datetime.utcnow() - timedelta(hours=3)
    desde = hoy - timedelta(days=15)
    date_from = desde.strftime("%Y-%m-%d")
    date_to = hoy.strftime("%Y-%m-%d")

    recolectados = {}
    json_capturados = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
            locale="es-CL",
            viewport={"width": 1366, "height": 900},
        )
        page = context.new_page()
        page.set_default_timeout(35000)

        def on_response(response):
            try:
                if "buscador.mercadopublico.cl" in response.url and "compra-agil" in response.url:
                    if response.status == 200:
                        ctype = response.headers.get("content-type", "")
                        if "json" in ctype or response.request.resource_type in ("xhr", "fetch"):
                            try:
                                json_capturados.append(response.json())
                            except Exception:
                                pass
                    else:
                        print(f"    [Aviso HTTP {response.status}] en {response.url}")
            except Exception:
                pass

        page.on("response", on_response)

        for kw in KEYWORDS:
            json_capturados.clear()
            kw_encoded = urllib.parse.quote(kw)
            url_buscador = (
                f"https://buscador.mercadopublico.cl/compra-agil"
                f"?date_from={date_from}&date_to={date_to}"
                f"&keywords={kw_encoded}&order_by=recent&region=all&status=2"
            )
            print(f"Buscando: {kw}...")

            try:
                page.goto(url_buscador, wait_until="domcontentloaded")
                # Esperar hasta 12s a que llegue algún JSON o se asiente la red
                for _ in range(12):
                    if json_capturados:
                        break
                    time.sleep(1)

                agregados_kw = 0
                for data in json_capturados:
                    agregados_kw += extraer_de_payload(data, kw, recolectados)

                if agregados_kw == 0:
                    texto_vis = page.inner_text("body")
                    if "Forbidden" in texto_vis or "Access Denied" in texto_vis or "403" in texto_vis:
                        print(f"  -> Posible bloqueo en página para '{kw}'")
                    else:
                        print(f"  -> 0 resultados JSON para '{kw}' (en rango {date_from} a {date_to})")
                else:
                    print(f"  -> {agregados_kw} nuevas capturadas para '{kw}'")

            except Exception as e:
                print(f"  -> Error en '{kw}': {e}")

            time.sleep(1.5)

        browser.close()

    items_lista = list(recolectados.values())
    print(f"Total único recolectado: {len(items_lista)}")

    if items_lista:
        res = requests.post(
            WEBHOOK_URL,
            json={"secret": API_SECRET, "items": items_lista},
            timeout=30,
        )
        print("Respuesta Google Sheets:", res.status_code, res.text)
    else:
        print("No se enviaron ítems a Google Sheets.")

if __name__ == "__main__":
    main()
