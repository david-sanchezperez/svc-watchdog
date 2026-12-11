# svc-watchdog

Dos preguntas distintas sobre tus proyectos que nadie hace por ti: "¿sigue
funcionando lo que ya tengo corriendo?" (`heartbeat`/`check`) y "¿sigue al
día lo que no reviso cada día?" (`ecosystem`). `systemd` ya te dice si un
proceso está vivo — esto comprueba las dos cosas que `systemd` no sabe.

## Por qué existe

`ai-trading-lab` tuvo `ibgateway.service` caído casi 3 meses sin que nadie
lo notara. El propio *health check* del scheduler lo reportaba cada 30
minutos (`ib_insync: FAIL`) — el proceso estaba "vivo", el log tenía la
señal correcta, y aun así el sistema generó señales de venta reales que
nunca pudo ejecutar, durante meses, sin que esa señal se tradujera jamás en
una alerta a nadie. El post-mortem completo está en
`ai-trading-lab/docs/CIERRE.md`.

Este repo es la respuesta mínima a esa historia: un patrón para que un
fallo silencioso se convierta en un mensaje de Telegram en menos de 15
minutos, no en 3 meses.

## Cómo funciona

Tres piezas:

1. **`svc_watchdog/heartbeat.py`** — se copia (no se instala como
   dependencia) dentro de cada proyecto que quieras vigilar. Una función,
   `beat(service, ok, detail)`, que llamas tras cada ciclo real de trabajo
   — "conectó al IMAP y procesó N correos", no "el bucle no ha crasheado".
2. **`svc_watchdog/check.py`** — UNA instancia en la máquina, corre cada 15
   min vía `systemd` timer, lee los heartbeats de todos los servicios
   configurados en `services.yaml` y manda una alerta a Telegram si alguno
   lleva demasiado sin reportar, o lleva varios fallos consecutivos.
3. **`svc_watchdog/ecosystem.py`** — un chequeo diario distinto, no de
   liveness sino de salud/vigencia: por cada repo de `~/code` con `.git`,
   cuántos commits va detrás de su remoto (`git fetch` + `rev-list`), si
   tiene tests y están en verde, si hay commits locales sin subir desde
   hace más de 3 días, y si el sitio público (espacio-latente.com, u otra
   URL que le pases) responde. Un único mensaje de Telegram, corto si todo
   está bien, con el detalle si no. Nace de un hallazgo real (11/12/2026):
   un fork de llama.cpp llevaba 834 commits sin actualizar sin que nadie
   lo notara, hasta que hizo falta a mano para probar un modelo nuevo.

## Quick start

```bash
pip install -r requirements.txt
cp services.yaml.example services.yaml   # añade tus servicios
cp .env.example .env                     # token/chat de Telegram para alertas
python3 -m svc_watchdog.check            # prueba manual (heartbeats)
python3 -m svc_watchdog.ecosystem --code-dir ~/code --site "espacio-latente=https://espacio-latente.com"
```

Para vigilar un servicio nuevo, copia `svc_watchdog/heartbeat.py` dentro de
su repo y, en su bucle principal:

```python
from heartbeat import beat

try:
    procesados = ejecutar_ciclo()
    beat("mi-servicio", ok=True, detail=f"{procesados} procesados")
except Exception as e:
    beat("mi-servicio", ok=False, detail=str(e))
    raise
```

## Instalar como timers (systemd --user)

```bash
cp systemd/*.service systemd/*.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now watchdog.timer      # heartbeats, cada 15 min
systemctl --user enable --now ecosystem.timer     # ecosistema, una vez al día (08:00)
```

## Primer caso real: inbox-organizer

Integrado como primera prueba real (no solo demo) — ver el commit que añade
la llamada a `beat()` en su bucle principal.
