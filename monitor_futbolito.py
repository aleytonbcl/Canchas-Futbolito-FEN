"""
Monitor de Canchas Futbolito - FEN UChile
==========================================
Revisa cada 2 minutos si hay cupos de futbolito y manda un email cuando
aparece uno nuevo. Anota en historial.csv cuándo aparece y se ocupa
cada cupo. Cada corrida dura ~5h40m; al terminar, el workflow
lanza la siguiente, así que queda vigilando todo el día.
"""

import requests
from bs4 import BeautifulSoup
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import time
import logging
from datetime import datetime


import os
import csv
from zoneinfo import ZoneInfo

DOCENCIAWEB_USER = os.environ.get("DOCENCIAWEB_USER", "")
DOCENCIAWEB_PASS = os.environ.get("DOCENCIAWEB_PASS", "")
EMAIL_ORIGEN     = os.environ.get("EMAIL_ORIGEN", "")
EMAIL_PASS       = os.environ.get("EMAIL_PASS", "")
EMAIL_DESTINO    = os.environ.get("EMAIL_DESTINO", "")
INTERVALO_MINUTOS = int(os.environ.get("INTERVALO_MINUTOS", "2"))
DURACION_MINUTOS  = int(os.environ.get("DURACION_MINUTOS", "340"))  # 5h40m, bajo el límite de 6h


ARCHIVO_HISTORIAL = "historial.csv"
COLUMNAS = ["fecha_hora", "evento", "actividad", "dia", "dia_semana", "horario", "cupos"]
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
TZ = ZoneInfo("America/Santiago")

URL_LOGIN      = "https://docenciaweb.fen.uchile.cl/"
URL_CANCHAS    = "https://docenciaweb.fen.uchile.cl/ActividadExtracurricular/ActividadesDeportivas"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    handlers=[
        logging.FileHandler("monitor_futbolito.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)


def hacer_login(session: requests.Session) -> bool:
    """.."""
    try:
        # 
        resp = session.get(URL_LOGIN, timeout=15)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")

        # 
        payload = {
            "username": DOCENCIAWEB_USER,
            "password": DOCENCIAWEB_PASS,
        }
        csrf = soup.find("input", {"name": "_token"}) or soup.find("input", {"name": "csrf_token"})
        if csrf:
            payload[csrf["name"]] = csrf.get("value", "")

        # 
        form = soup.find("form")
        action = URL_LOGIN
        if form and form.get("action"):
            action = form["action"]
            if not action.startswith("http"):
                action = "https://docenciaweb.fen.uchile.cl" + action

        resp2 = session.post(action, data=payload, timeout=15)
        resp2.raise_for_status()

        # 
        if "Cerrar Sesión" in resp2.text or "logout" in resp2.text.lower() or "Mis Cursos" in resp2.text:
            log.info("Login exitoso ✓")
            return True
        else:
            log.warning("Login falló — revisa usuario/contraseña")
            return False

    except Exception as e:
        log.error(f"Error en login: {e}")
        return False


def buscar_canchas_disponibles(session: requests.Session) -> list[dict]:
    """
    Scrapeea la tabla de actividades deportivas.
    Devuelve lista de dicts con las canchas de futbolito con cupos > 0.
    """
    try:
        resp = session.get(URL_CANCHAS, timeout=15)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        tabla = soup.find("table")
        if not tabla:
            log.warning("No se encontró tabla en la página")
            return []

        canchas = []
        filas = tabla.find_all("tr")[1:]  # Salta el header

        for fila in filas:
            celdas = fila.find_all("td")
            if len(celdas) < 4:
                continue

            actividad = celdas[0].get_text(strip=True)
            dia       = celdas[1].get_text(strip=True)
            horario   = celdas[2].get_text(strip=True)
            cupos_txt = celdas[3].get_text(strip=True)

            # Filtra solo futbolito
            if "FUTBOLITO" not in actividad.upper():
                continue

            try:
                cupos = int(cupos_txt)
            except ValueError:
                continue

            if cupos > 0:
                canchas.append({
                    "actividad": actividad,
                    "dia":       dia,
                    "horario":   horario,
                    "cupos":     cupos,
                })

        return canchas

    except Exception as e:
        log.error(f"Error al scrapear canchas: {e}")
        return []


def enviar_email(canchas: list[dict]) -> None:
    """Manda un email con las canchas disponibles encontradas."""
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"🟢 ¡Cupos de futbolito disponibles! ({len(canchas)} opción(es))"
        msg["From"]    = EMAIL_ORIGEN
        msg["To"]      = EMAIL_DESTINO

        # Construye tabla HTML con las canchas
        filas_html = ""
        filas_txt  = ""
        for c in canchas:
            filas_html += f"""
            <tr>
              <td style="padding:8px;border:1px solid #ddd">{c['actividad']}</td>
              <td style="padding:8px;border:1px solid #ddd">{c['dia']}</td>
              <td style="padding:8px;border:1px solid #ddd">{c['horario']}</td>
              <td style="padding:8px;border:1px solid #ddd;text-align:center"><b>{c['cupos']}</b></td>
            </tr>"""
            filas_txt += f"  • {c['actividad']} | {c['dia']} | {c['horario']} | {c['cupos']} cupo(s)\n"

        html = f"""
        <html><body>
        <h2 style="color:#1a5276">¡Hay canchas de futbolito disponibles!</h2>
        <p>Se detectaron los siguientes cupos en <b>docenciaweb.fen.uchile.cl</b>:</p>
        <table style="border-collapse:collapse;width:100%">
          <tr style="background:#2e86c1;color:white">
            <th style="padding:8px">Actividad</th>
            <th style="padding:8px">Día</th>
            <th style="padding:8px">Horario</th>
            <th style="padding:8px">Cupos</th>
          </tr>
          {filas_html}
        </table>
        <br>
        <a href="{URL_CANCHAS}" style="background:#1a5276;color:white;padding:10px 20px;text-decoration:none;border-radius:5px">
          👉 Ir a reservar ahora
        </a>
        <br><br>
        <small style="color:#888">Detectado el {datetime.now().strftime('%d/%m/%Y a las %H:%M')}</small>
        </body></html>
        """

        texto_plano = (
            f"¡Canchas de futbolito disponibles!\n\n"
            f"{filas_txt}\n"
            f"Reserva en: {URL_CANCHAS}\n"
            f"Detectado: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )

        msg.attach(MIMEText(texto_plano, "plain"))
        msg.attach(MIMEText(html, "html"))

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(EMAIL_ORIGEN, EMAIL_PASS)
            destinatarios = [e.strip() for e in EMAIL_DESTINO.split(",")]
            server.sendmail(EMAIL_ORIGEN, destinatarios, msg.as_string())

        log.info(f"Email enviado a {EMAIL_DESTINO} ✓")

    except Exception as e:
        log.error(f"Error al enviar email: {e}")


# ───────────── Historial ─────────────

def clave(c: dict) -> tuple:
    return (c["actividad"], c["dia"], c["horario"])


def dia_semana(dia: str) -> str:
    try:
        return DIAS[datetime.strptime(dia, "%d-%m-%Y").weekday()]
    except ValueError:
        return ""


def cargar_abiertas() -> set:
    """Cupos cuyo último evento en el historial es 'aparecio' (siguen disponibles)."""
    abiertas = set()
    if not os.path.exists(ARCHIVO_HISTORIAL):
        return abiertas
    with open(ARCHIVO_HISTORIAL, encoding="utf-8", newline="") as f:
        for fila in csv.DictReader(f):
            k = (fila["actividad"], fila["dia"], fila["horario"])
            if fila["evento"] == "aparecio":
                abiertas.add(k)
            else:
                abiertas.discard(k)
    return abiertas


def anotar(evento: str, c: dict) -> None:
    nuevo = not os.path.exists(ARCHIVO_HISTORIAL)
    with open(ARCHIVO_HISTORIAL, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS)
        if nuevo:
            w.writeheader()
        w.writerow({
            "fecha_hora": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"),
            "evento":     evento,
            "actividad":  c["actividad"],
            "dia":        c["dia"],
            "dia_semana": dia_semana(c["dia"]),
            "horario":    c["horario"],
            "cupos":      c.get("cupos", 0),
        })


# Cupos disponibles en la revisión anterior. Parte con lo que dejó la corrida
# anterior, así no se repite el correo ni el registro al empezar una corrida nueva.
disponibles: dict = {k: {"actividad": k[0], "dia": k[1], "horario": k[2]} for k in cargar_abiertas()}


def revisar_una_vez() -> None:
    """Login → lee la tabla → avisa y anota lo que cambió."""
    log.info("Iniciando revisión...")

    with requests.Session() as session:
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

        if not hacer_login(session):
            log.error("No se pudo hacer login, saltando esta revisión")
            return

        canchas = buscar_canchas_disponibles(session)
        actuales = {clave(c): c for c in canchas}

        nuevas = [c for k, c in actuales.items() if k not in disponibles]
        ocupadas = [c for k, c in disponibles.items() if k not in actuales]

        for c in ocupadas:
            log.info(f"  ✗ Se ocupó: {c['dia']} | {c['horario']}")
            anotar("se_ocupo", c)

        if nuevas:
            log.info(f"¡{len(nuevas)} cancha(s) nueva(s)!")
            for c in nuevas:
                log.info(f"  → {c['actividad']} | {c['dia']} | {c['horario']} | {c['cupos']} cupo(s)")
                anotar("aparecio", c)
            enviar_email(nuevas)
        elif canchas:
            log.info(f"Sin novedades ({len(canchas)} cancha(s) con cupo ya avisada(s))")
        else:
            log.info("Sin cupos disponibles por ahora")

        disponibles.clear()
        disponibles.update(actuales)


def main():
    log.info("=" * 50)
    log.info(f"Monitor Futbolito FEN — cada {INTERVALO_MINUTOS} min por {DURACION_MINUTOS} min")
    log.info("=" * 50)

    fin = time.time() + DURACION_MINUTOS * 60
    n = 0
    while True:
        n += 1
        log.info(f"Revisión {n}")
        try:
            revisar_una_vez()
        except Exception as e:
            log.error(f"Error en la revisión: {e}")
        if time.time() + INTERVALO_MINUTOS * 60 > fin:
            break
        time.sleep(INTERVALO_MINUTOS * 60)

    log.info("Fin de esta corrida; el workflow lanza la siguiente.")


if __name__ == "__main__":
    main()
