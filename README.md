# svc-watchdog

Un *dead man's switch* diminuto para servicios de larga duración: no
comprueba "¿está vivo el proceso?" (eso ya lo hace `systemd`), comprueba
"¿la última vez que este servicio intentó hacer su trabajo, lo consiguió?".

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

Dos piezas, deliberadamente separadas:

1. **`svc_watchdog/heartbeat.py`** — se copia (no se instala como
   dependencia) dentro de cada proyecto que quieras vigilar. Una función,
   `beat(service, ok, detail)`, que llamas tras cada ciclo real de trabajo
   — "conectó al IMAP y procesó N correos", no "el bucle no ha crasheado".
2. **Este repo** — UNA instancia en la máquina, corre cada 15 min vía
   `systemd` timer, lee los heartbeats de todos los servicios configurados
   en `services.yaml` y manda una alerta a Telegram si alguno lleva
   demasiado sin reportar, o lleva varios fallos consecutivos.

## Quick start

```bash
pip install -r requirements.txt
cp services.yaml.example services.yaml   # añade tus servicios
cp .env.example .env                     # token/chat de Telegram para alertas
python3 -m svc_watchdog.check            # prueba manual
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

## Instalar como timer (systemd --user)

```bash
cp systemd/watchdog.service systemd/watchdog.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now watchdog.timer
```

## Primer caso real: inbox-organizer

Integrado como primera prueba real (no solo demo) — ver el commit que añade
la llamada a `beat()` en su bucle principal.
