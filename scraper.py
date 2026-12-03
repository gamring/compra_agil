Python
import os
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
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(iso_str)

def main():
    hoy = datetime.utcnow() - timedelta(hours=3)
    desde = hoy - timedelta(days=7)
    date_from = desde.strftime("%Y-%m-%d")
    date_to = hoy.strftime("%Y-%m-%d")

    recolectados = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="es-CL",
        )
        page = context.new_page()

        for kw in KEYWORDS:
            kw_encoded = urllib.parse.quote(kw)
            url_buscador = (
                f"https://buscador.mercadopublico.cl/compra-agil"
                f"?date_from={date_from}&date_to={date_to}"
                f"&keywords={kw_encoded}&order_by=recent&region=all&status=2"
            )
            print(f"Buscando: {kw}...")

            try:
                with page.expect_response(
                    lambda r: "api.buscador.mercadopublico.cl/compra-agil" in r.url and r.status == 200,
                    timeout=20000,
                ) as resp_info:
                    page.goto(url_buscador, wait_until="domcontentloaded")

                data = resp_info.value.json()
                payload = data.get("payload") or {}
                resultados = (
                    payload.get("resultados")
                    or payload.get("results")
                    or next((v for v in payload.values() if isinstance(v, list)), [])
                )

                for item in resultados:
                    codigo = str(item.get("codigo") or item.get("id") or "").strip()
                    if not codigo or codigo in recolectados:
                        continue

                    recolectados[codigo] = {
                        "codigo": codigo,
                        "nombre": item.get("nombre", ""),
                        "organismo": item.get("organismo", "Organismo Público"),
                        "region": item.get("region") or item.get("nombre_region") or item.get("unidad") or "Nacional",
                        "monto": item.get("monto_disponible_CLP") or item.get("monto_disponible") or 0,
                        "cierre": formatear_fecha(item.get("fecha_cierre")),
                        "keyword": kw,
                        "url": f"https://buscador.mercadopublico.cl/ficha?code={urllib.parse.quote(codigo)}",
                    }

                print(f"  -> {len(resultados)} encontradas")
            except Exception as e:
                print(f"  -> Sin datos en '{kw}': {e}")

            time.sleep(1.5)

        browser.close()

    items_lista = list(recolectados.values())
    print(f"Total único enviado a Google Sheets: {len(items_lista)}")

    if items_lista:
        res = requests.post(
            WEBHOOK_URL,
            json={"secret": API_SECRET, "items": items_lista},
            timeout=30,
        )
        print("Respuesta Google Sheets:", res.status_code, res.text)

if __name__ == "__main__":
    main()
Archivo 2: .github/workflows/radar.yml

YAML
name: Radar Compra Agil

on:
  schedule:
    # Ejecuta cada 1 hora entre 08:00 y 21:00 hora Chile (11:00 a 00:00 UTC)
    - cron: "0 11-23,0 * * *"
  workflow_dispatch:

jobs:
  rastrear:
    runs-on: ubuntu-latest
    steps:
      - name: Descargar repositorio
        uses: actions/checkout@v4

      - name: Configurar Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Instalar dependencias y Chromium
        run: |
          pip install requests playwright
          playwright install chromium --with-deps

      - name: Ejecutar rastreador
        env:
          APPS_SCRIPT_URL: ${{ secrets.APPS_SCRIPT_URL }}
          API_SECRET: ${{ secrets.API_SECRET }}
        run: python scraper.py
