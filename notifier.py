"""
Notificaciones push via ntfy.sh hacia el iPhone.
Los emojis se manejan via tags (no en headers) para evitar problemas
de encoding latin-1 en headers HTTP.
"""

import requests


def send_notification(
    topic: str,
    title: str,
    message: str,
    priority: str = "default",
    tags: list[str] | None = None,
    base_url: str = "https://ntfy.sh",
) -> bool:
    """
    Envía una notificación via ntfy.sh.

    priority: 'min' | 'low' | 'default' | 'high' | 'urgent'
    tags: lista de nombres de emojis ntfy (ej: ['white_check_mark'])
          ver: https://docs.ntfy.sh/emojis/

    El title NO debe contener emojis Unicode directos (HTTP headers son latin-1).
    El message SI puede contener emojis (va en el body con UTF-8).

    Devuelve True si la notificación se envió correctamente.
    """
    url = f"{base_url}/{topic}"
    headers = {
        "Title": title,
        "Priority": priority,
    }
    if tags:
        headers["Tags"] = ",".join(tags)

    try:
        response = requests.post(
            url,
            data=message.encode("utf-8"),
            headers=headers,
            timeout=10,
        )
        response.raise_for_status()
        return True
    except requests.RequestException as e:
        print(f"⚠️  No se pudo enviar notificación: {e}")
        return False


def notify_success(topic: str, context_name: str, audio_filename: str,
                   elapsed_minutes: float, base_url: str = "https://ntfy.sh"):
    """Notificación de éxito al terminar un procesamiento."""
    return send_notification(
        topic=topic,
        title=f"Resumen listo ({context_name})",
        message=f"{audio_filename}\nProcesado en {elapsed_minutes:.1f} min",
        priority="default",
        tags=["white_check_mark"],
        base_url=base_url,
    )


def notify_error(topic: str, context_name: str, audio_filename: str,
                 error_message: str, base_url: str = "https://ntfy.sh"):
    """Notificación de error en procesamiento."""
    return send_notification(
        topic=topic,
        title=f"Error procesando ({context_name})",
        message=f"{audio_filename}\n{error_message}",
        priority="high",
        tags=["x", "warning"],
        base_url=base_url,
    )


def notify_shutdown(topic: str, idle_minutes: int,
                    base_url: str = "https://ntfy.sh"):
    """Notificación cuando la VM se va a apagar por inactividad."""
    return send_notification(
        topic=topic,
        title="VM Whisper apagandose",
        message=f"Sin actividad por {idle_minutes} min. Apagando.",
        priority="low",
        tags=["sleeping"],
        base_url=base_url,
    )
