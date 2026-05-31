"""
Monitor de Canchas Futbolito - FEN UChile
==========================================
Revisa cada 10 minutos si hay cupos disponibles en canchas de futbolito.
Cuando encuentra cupos, manda un email de alerta.

SETUP:
1. pip install requests beautifulsoup4
2. Edita la sección CONFIGURACIÓN con tus datos
3. Para el email, necesitas habilitar "Contraseñas de aplicación" en Gmail:
   https://myaccount.google.com/apppasswords
4. Corre el script: python monitor_futbolito.py

Para que corra en segundo plano (Windows):
   pythonw monitor_futbolito.py

Para que corra en segundo plano (Mac/Linux):
   nohup python monitor_futbolito.py &
"""

import requests
from bs4 import BeautifulSoup
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import time
import logging
from datetime import datetime

# ─────────────────────────────────────────
#  CONFIGURACIÓN — edita esto con tus datos
# ─────────────────────────────────────────

DOCENCIAWEB_USER = "aleytonb"        # ej: "aleytonb"
DOCENCIAWEB_PASS = "220506Aa7"     # contraseña de docenciaweb

# Email desde el que se manda la alerta (necesita ser Gmail)
EMAIL_ORIGEN      = "agustin.leyton.b@gmail.com"
EMAIL_PASS        = "hztd rbpm ggzw uosx"  # Contraseña de aplicación Gmail (no tu contraseña normal)
                                            # Créala en: myaccount.google.com/apppasswords

# Email donde quieres recibir la alerta
EMAIL_DESTINO     = "aleytonb@fen.uchile.cl"

# Cuántos minutos esperar entre cada revisión
INTERVALO_MINUTOS = 10

# ─────────────────────────────────────────
#  NO TOCAR LO QUE SIGUE
# ─────────────────────────────────────────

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
    """Hace login en docenciaweb y devuelve True si fue exitoso."""
    try:
        # Primero carga la página para obtener cookies y posible token CSRF
        resp = session.get(URL_LOGIN, timeout=15)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")

        # Busca token CSRF si existe (algunos formularios lo incluyen)
        payload = {
            "username": DOCENCIAWEB_USER,
            "password": DOCENCIAWEB_PASS,
        }
        csrf = soup.find("input", {"name": "_token"}) or soup.find("input", {"name": "csrf_token"})
        if csrf:
            payload[csrf["name"]] = csrf.get("value", "")

        # Busca la acción del formulario
        form = soup.find("form")
        action = URL_LOGIN
        if form and form.get("action"):
            action = form["action"]
            if not action.startswith("http"):
                action = "https://docenciaweb.fen.uchile.cl" + action

        resp2 = session.post(action, data=payload, timeout=15)
        resp2.raise_for_status()

        # Verifica si el login fue exitoso buscando texto que solo aparece al estar logueado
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
            server.sendmail(EMAIL_ORIGEN, EMAIL_DESTINO, msg.as_string())

        log.info(f"Email enviado a {EMAIL_DESTINO} ✓")

    except Exception as e:
        log.error(f"Error al enviar email: {e}")


def revisar_una_vez() -> None:
    """Hace una revisión completa: login → scraping → notificación si hay cupos."""
    log.info("Iniciando revisión...")

    with requests.Session() as session:
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

        if not hacer_login(session):
            log.error("No se pudo hacer login, saltando esta revisión")
            return

        canchas = buscar_canchas_disponibles(session)

        if canchas:
            log.info(f"¡{len(canchas)} cancha(s) disponible(s) encontrada(s)!")
            for c in canchas:
                log.info(f"  → {c['actividad']} | {c['dia']} | {c['horario']} | {c['cupos']} cupo(s)")
            enviar_email(canchas)
        else:
            log.info("Sin cupos disponibles por ahora")


def main():
    log.info("=" * 50)
    log.info("Monitor Futbolito FEN — Iniciado")
    log.info(f"Revisando cada {INTERVALO_MINUTOS} minutos")
    log.info("=" * 50)

    while True:
        try:
            revisar_una_vez()
        except Exception as e:
            log.error(f"Error inesperado: {e}")

        log.info(f"Próxima revisión en {INTERVALO_MINUTOS} minutos...")
        time.sleep(INTERVALO_MINUTOS * 60)


if __name__ == "__main__":
    main()
