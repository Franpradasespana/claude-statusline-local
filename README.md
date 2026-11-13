# claude-statusline-local

Línea de estado para [Claude Code](https://code.claude.com/docs/en/statusline) que muestra el contexto y el uso de los límites de 5 horas y 7 días, sin tener que lanzar `/usage`.

```text
◆ Opus 5.5 │ mi-proyecto/main
Context: ▰▰▱▱▱ 30% │ ↑12k ↓3.4k │ 5h: ▰▱▱▱▱ 23% (2h4m) │ 7d: ▰▰▱▱▱ 41% (2d7h) │ Sesión: 12m34s
```

Entre paréntesis, lo que falta para que se reinicie cada límite. «Sesión» es el tiempo que lleva abierta la sesión de Claude Code.

## Privacidad

El script solo usa la biblioteca estándar de Python y los datos que Claude Code le pasa por la entrada estándar:

- No lee credenciales ni tokens.
- No abre conexiones de red.
- No escribe archivos.
- Solo ejecuta un comando externo: `git rev-parse`, en local, para mostrar la rama.

Los porcentajes salen del campo `rate_limits` que entrega Claude Code. Claude Code sigue comunicándose con Anthropic como de costumbre; el script solo muestra el resultado.

## Requisitos

- Claude Code con una suscripción Pro, Max o Ultra (`rate_limits` no aparece en otros tipos de cuenta, salvo detrás de un gateway de Claude con límite de gasto).
- Python 3.
- Git, opcional, para mostrar la rama.

## Instalación

Copia el script:

```bash
mkdir -p ~/.claude/statusline-local
cp statusline.py ~/.claude/statusline-local/statusline.py
```

Añade este bloque a `~/.claude/settings.json`, conservando el resto de tus ajustes:

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 ~/.claude/statusline-local/statusline.py"
  }
}
```

Para desinstalarlo, borra el bloque `statusLine` y la carpeta `~/.claude/statusline-local`.

## Opciones

Se configuran con variables de entorno, por ejemplo en el bloque `env` de `settings.json`. `1` muestra el dato y `0` lo oculta.

| Variable | Por defecto | Qué controla |
|---|---|---|
| `CQB_REMAINING` | `0` | Con `1`, muestra lo que queda en vez de lo consumido |
| `CQB_BAR` | `1` | Barras de los límites |
| `CQB_RESET` | `1` | Tiempo hasta el reinicio |
| `CQB_PACE` | `0` | Si vas por encima o por debajo del ritmo esperado |
| `CQB_TOKENS` | `1` | Tokens de entrada y salida |
| `CQB_DURATION` | `1` | Duración de la sesión |
| `CQB_BRANCH` | `1` | Rama de git |
| `CQB_COST` | `0` | Coste estimado de la sesión |
| `CQB_CONTEXT_SIZE` | `0` | Tamaño de la ventana de contexto |
| `CQB_MAX_WIDTH` | Ancho del terminal | Ancho máximo de la línea |

## Limitaciones

- Los porcentajes aparecen tras la primera respuesta de la sesión; hasta entonces se ve `5h: --`.
- Se actualizan con las respuestas, así que el consumo de otra sesión no se ve hasta tu siguiente mensaje.
- No muestra los créditos de uso adicional.

## Origen y licencia

Basado en [claude-usage-monitor](https://github.com/aiedwardyi/claude-usage-monitor) v0.2.2 de Edward Yi. A diferencia del original, no consulta la API de uso con tu token, sino que utiliza los datos que entrega Claude Code.

Este proyecto no está afiliado a Anthropic ni al autor original. Se distribuye bajo licencia MIT: consulta [LICENSE](LICENSE).
