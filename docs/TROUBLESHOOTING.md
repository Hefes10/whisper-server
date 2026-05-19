# Troubleshooting

Problemas comunes y soluciones, ordenados por área.

---

## Problemas con drivers NVIDIA

### `nvidia-smi: command not found`

Los drivers no se instalaron o no se cargaron.

```bash
# Verificar que el paquete esté instalado
dpkg -l | grep nvidia-driver

# Si no aparece, reinstalar
sudo apt install --reinstall -y nvidia-driver-570

# Verificar que se compiló el módulo DKMS
dkms status
```

Reboot y volver a probar.

### `nvidia-smi: NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver`

El módulo no está cargado. Verificar:

```bash
lsmod | grep nvidia
```

Si no aparece nada, verificar que `nouveau` no esté bloqueando:

```bash
lsmod | grep nouveau
```

Si aparece nouveau, está fallando el blacklist. Crear archivo manualmente:

```bash
sudo nano /etc/modprobe.d/blacklist-nouveau.conf
```

Contenido:
```
blacklist nouveau
options nouveau modeset=0
```

Y regenerar initramfs:

```bash
sudo update-initramfs -u
sudo reboot
```

### `Failed to initialize NVML: Unknown Error`

Suele pasar después de upgrade del kernel. El driver compilado para un kernel viejo no funciona con el nuevo.

```bash
# Recompilar el módulo DKMS para el kernel actual
sudo dkms autoinstall

# O reinstalar el driver
sudo apt install --reinstall -y nvidia-driver-570
sudo reboot
```

---

## Problemas con CUDA / faster-whisper

### `RuntimeError: Library libcublas.so.12 is not found or cannot be loaded`

ctranslate2 (motor de faster-whisper) requiere libcublas y libcudnn, pero no vienen embebidas. Hay que instalar los wheels de NVIDIA:

```bash
cd ~/whisper-server
uv add nvidia-cublas-cu12 nvidia-cudnn-cu12
```

Si el error persiste corriendo manualmente, es porque `LD_LIBRARY_PATH` no incluye las rutas. La función `setup_cuda_libs()` en `transcriber.py` debería resolverlo automáticamente, pero si corre como servicio systemd, hay que setearlo en el archivo de servicio.

Verificar que `whisper-watcher.service` tenga la línea:

```
Environment=LD_LIBRARY_PATH=/home/hefes/whisper-server/.venv/lib/python3.11/site-packages/nvidia/cublas/lib:/home/hefes/whisper-server/.venv/lib/python3.11/site-packages/nvidia/cudnn/lib
```

Y reiniciar el servicio:

```bash
sudo systemctl daemon-reload
sudo systemctl restart whisper-watcher.service
```

### `OutOfMemoryError` / `CUDA out of memory`

Estás cargando un modelo más grande de lo que tu VRAM permite. Para 1050 Ti (4 GB):
- `tiny`, `base`, `small`, `medium` con INT8: OK
- `large-v3` con INT8: justo, puede fallar a veces
- `large-v3-turbo` con INT8: mejor que large-v3, suele entrar
- Cualquier modelo con FP32 o FP16: probable OOM

Solución: cambiar `whisper_compute_type: int8` y `whisper_model: medium` en `config.yaml`.

### `RuntimeError: CUDA error: no kernel image is available for execution on the device`

Tu GPU es muy vieja para la versión de CUDA instalada, o demasiado nueva para los binarios precompilados.

Verificar compute capability de tu GPU:
```bash
nvidia-smi --query-gpu=compute_cap --format=csv
```

faster-whisper requiere compute capability >= 6.0. Si tu GPU es Kepler (3.5) o Maxwell (5.x), no es compatible.

---

## Problemas con SMB / fileserver

### `mount error(13): Permission denied`

Credenciales SMB incorrectas. Verificar `/etc/samba/credentials-transcripciones`:

```bash
sudo cat /etc/samba/credentials-transcripciones
```

Probar manualmente:

```bash
smbclient //IP-FILESERVER/transcripciones -U tuusuario
```

Si esto pide password y la rechaza, el problema está en el lado del fileserver. Reseteá la password de Samba:

```bash
# En el fileserver
sudo smbpasswd -a tuusuario
```

### `mount error(115): Operation now in progress`

El fileserver no responde. Verificar:

```bash
ping IP-FILESERVER
smbclient -L //IP-FILESERVER -U tuusuario
```

Si el ping falla, problema de red. Si responde el ping pero falla smbclient, verificar firewall del fileserver (puertos 139, 445).

### `mount error(2): No such file or directory`

El share no existe o tiene otro nombre. Listar shares disponibles:

```bash
smbclient -L //IP-FILESERVER -U tuusuario
```

Asegurarse que el path en `/etc/fstab` use el nombre exacto del share.

### El montaje no persiste tras reboot

Verificar `/etc/fstab`:

```bash
cat /etc/fstab | grep transcripciones
```

Debe tener `x-systemd.automount` y `nofail` para que funcione bien con cifs.

Probar manualmente:
```bash
sudo umount /mnt/transcripciones 2>/dev/null
sudo mount -a
ls /mnt/transcripciones
```

Si falla, revisar logs:
```bash
sudo journalctl -xe | grep cifs
```

### Permisos incorrectos en archivos creados

Los archivos creados por el watcher aparecen con UID/GID raros en el fileserver.

Verificar opciones de montaje:

```bash
mount | grep transcripciones
```

Debe incluir `uid=1000,gid=1000` (ajustar a tu usuario).

Y del lado del fileserver, el share debe tener `force user` y `force group` correctos en `smb.conf`.

---

## Problemas con el servicio systemd

### `whisper-watcher.service: failed to start`

Verificar el log completo:

```bash
sudo journalctl -u whisper-watcher.service -n 50
```

Causas comunes:
- **Path incorrecto** en `WorkingDirectory` o `ExecStart` del archivo de servicio
- **API key inválida** en `/etc/whisper-server.env`
- **Montaje SMB no disponible** al arrancar (revisar `Requires=mnt-transcripciones.mount`)

### El servicio arranca pero crashea inmediatamente

Probablemente un error de Python. Logs:

```bash
sudo journalctl -u whisper-watcher.service -n 100
```

Buscar tracebacks. Errores comunes:
- `KeyError` en `config.yaml`: alguna entrada esperada falta
- `FileNotFoundError`: paths de contextos no existen
- `ModuleNotFoundError`: dependencias faltantes (correr `uv sync`)

### El servicio se reinicia constantemente

systemd está cumpliendo `Restart=on-failure`. Causa raíz en logs:

```bash
sudo journalctl -u whisper-watcher.service -n 200
```

Si encontrás el bucle de error, **detener temporalmente** para investigar:

```bash
sudo systemctl stop whisper-watcher.service
```

Probar correr manualmente:

```bash
cd ~/whisper-server
source /etc/whisper-server.env
uv run watcher.py
```

Ver el error en vivo y arreglarlo antes de re-habilitar el servicio.

### El servicio no arranca al boot

```bash
sudo systemctl is-enabled whisper-watcher.service
```

Si dice `disabled`:
```bash
sudo systemctl enable whisper-watcher.service
```

Si dice `enabled` pero no arranca, verificar que el montaje SMB esté listo:

```bash
sudo systemctl status mnt-transcripciones.mount
```

---

## Problemas con la API de Claude

### `OverloadedError: 529`

API de Claude sobrecargada. **No es problema tuyo**.

El sistema ya hace retry automático con backoff exponencial (5 intentos en ~5 min). Si igual falla los 5, el archivo va a `errores/`.

Reprocesar:
```bash
mv /mnt/transcripciones/contexto/errores/archivo.mkv /mnt/transcripciones/contexto/inbox/
```

### `AuthenticationError: 401`

API key inválida o revocada.

1. Ir a [console.anthropic.com](https://console.anthropic.com) → Settings → API Keys
2. Verificar que tu key esté activa
3. Si no, crear una nueva
4. Actualizar `/etc/whisper-server.env`:
   ```bash
   sudo nano /etc/whisper-server.env
   ```
5. Reiniciar servicio:
   ```bash
   sudo systemctl restart whisper-watcher.service
   ```

### `RateLimitError: 429`

Estás haciendo demasiados requests muy rápido. Raro porque el sistema es secuencial. Posibles causas:
- Múltiples instancias del watcher corriendo (verificar con `ps aux | grep watcher`)
- Otra app usando la misma key intensivamente

El sistema ya tiene retry para 429, así que se resuelve solo.

### `BadRequestError: 400 - The model is overloaded`

Modelo específico no disponible momentáneamente. Probar cambiar a otro modelo en `config.yaml`:

```yaml
contexts:
  trabajo:
    model: claude-sonnet-4-5  # en lugar de opus
```

---

## Problemas con notificaciones ntfy

### No llegan notificaciones al iPhone

1. **Verificar suscripción**: abrir app ntfy en iPhone, confirmar que estás suscrito al topic exacto que está en `config.yaml`.

2. **Verificar permisos de notificación** en el iPhone: Settings → Notifications → ntfy → Allow Notifications.

3. **Probar manualmente** desde la VM:
   ```bash
   curl -d "test" https://ntfy.sh/tu-topic
   ```
   Si esto llega al iPhone, el problema está en `notifier.py`. Si no llega, problema de suscripción.

4. **Verificar internet** desde la VM:
   ```bash
   curl https://ntfy.sh
   ```

### `UnicodeEncodeError: 'latin-1' codec can't encode character`

Estás poniendo emojis Unicode en el título de la notificación. HTTP headers solo soportan latin-1.

Solución: usar `tags` para los emojis, no ponerlos directos en el título. Ver el código actual de `notifier.py` que ya maneja esto.

---

## Problemas con el watcher

### Archivos no se detectan

1. Verificar que están en el path correcto:
   ```bash
   ls /mnt/transcripciones/trabajo/inbox/
   ```

2. Verificar que la extensión está en `audio_extensions` del `config.yaml`.

3. Verificar que el servicio está corriendo:
   ```bash
   sudo systemctl status whisper-watcher.service
   ```

4. Ver logs en vivo cuando subís un archivo:
   ```bash
   sudo journalctl -u whisper-watcher.service -f
   ```
   Deberías ver "📥 Detectado: ..." dentro de 10 segundos de subido el archivo.

### Archivos quedan trabados en `procesando/`

Esto pasa si el watcher crasheó durante el procesamiento. systemd lo reinicia pero los archivos en `procesando/` no se re-detectan (por diseño).

**Recovery manual**:
```bash
mv /mnt/transcripciones/contexto/procesando/* /mnt/transcripciones/contexto/inbox/
```

Y se reprocesan automáticamente.

### El watcher procesa el mismo archivo varias veces

No debería pasar porque mueve el archivo a `procesando/` antes de procesar. Si pasa, verificar que el watcher tiene permisos de escritura en el share SMB.

```bash
touch /mnt/transcripciones/trabajo/inbox/test.txt
rm /mnt/transcripciones/trabajo/inbox/test.txt
```

Si falla, problema de permisos en el montaje SMB.

---

## Problemas con auto-shutdown

### La VM no se apaga después de inactividad

1. Verificar configuración:
   ```bash
   grep idle_minutes ~/whisper-server/config.yaml
   ```

2. Verificar que `sudo shutdown` esté permitido sin password:
   ```bash
   sudo -n /sbin/shutdown --help
   ```
   Si pide password, falta configurar `/etc/sudoers.d/whisper-shutdown`.

3. Verificar logs:
   ```bash
   sudo journalctl -u whisper-watcher.service -f
   ```
   Deberías ver "💤 Sin actividad por X min. Apagando VM..." cuando llega el momento.

### La VM se apaga mientras está procesando

Bug raro. Verificar que `has_active_work()` está detectando bien los archivos en `procesando/`.

Si lo querés desactivar temporalmente, en `config.yaml`:
```yaml
idle_minutes_before_shutdown: 9999
```

---

## Problemas con WoL (Wake on LAN)

### El paquete WoL no prende la VM

1. **Verificar que está habilitado en Proxmox**: VM → Options → Wake On LAN: enabled.

2. **MAC correcta**: verificar con:
   ```bash
   qm config XXX | grep net0
   ```

3. **VM apagada correctamente** (no suspended): WoL solo funciona desde poweroff, no desde sleep/pause.

4. **Probar desde el mismo segmento de red**: WoL no atraviesa routers por default (es L2).

5. **Si tenés switch con VLANs**: asegurarse que broadcast permitido en la VLAN.

---

## Otros problemas

### `Permission denied` al ejecutar `uv run`

```bash
ls -la ~/.local/bin/uv
```

Si no es ejecutable:
```bash
chmod +x ~/.local/bin/uv
```

### El espacio en disco se llena rápido

Verificar:
```bash
df -h /mnt/transcripciones
du -sh /mnt/transcripciones/*
```

El cleanup automático borra audios > 5 días. Si los archivos son muy frecuentes o muy grandes, reducir `AUDIO_RETENTION_DAYS` en `watcher.py`.

### Tildes y caracteres especiales aparecen mal

Problema de encoding. Verificar:
- Montaje SMB con `iocharset=utf8`
- Locale de la VM:
  ```bash
  locale
  ```
  Debería ser UTF-8.

Si no:
```bash
sudo locale-gen es_AR.UTF-8
sudo update-locale LANG=es_AR.UTF-8
```

Reboot.

### `nano` no funciona vía SSH

Si usás Ghostty u otra terminal moderna:
```bash
export TERM=xterm-256color
```

O instalar terminfo correcto. Ver issue común en `nano: error opening terminal: xterm-ghostty`.

---

## Cómo pedir ayuda

Si nada de lo anterior funciona, recolectá esta info antes de pedir ayuda:

```bash
# Versiones
uname -a
lsb_release -a
nvidia-smi
python3 --version
uv --version

# Estado del servicio
sudo systemctl status whisper-watcher.service

# Últimos 100 logs
sudo journalctl -u whisper-watcher.service -n 100 --no-pager

# Config (CUIDADO: ofuscá la API key antes de compartir)
cat ~/whisper-server/config.yaml

# Estructura de carpetas
ls -la /mnt/transcripciones/
```

Y describir:
1. Qué intentaste hacer
2. Qué esperabas que pasara
3. Qué pasó realmente
4. El error exacto (copiá texto, no screenshot si podés)
