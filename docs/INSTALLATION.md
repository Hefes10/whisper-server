# Guía de instalación

Esta guía asume que partís de cero. Si ya tenés algunas piezas, saltea los pasos correspondientes.

## Requisitos

### Hardware

- Servidor con CPU x86_64 (Intel/AMD) que soporte virtualización (VT-x/AMD-V) e IOMMU
- GPU NVIDIA (probado con GTX 1050 Ti 4GB, debería funcionar con cualquier Pascal+ con CUDA 12 support)
- Al menos 16 GB RAM en el host (8 GB para la VM, 8 para Proxmox y otras VMs)
- Al menos 100 GB de almacenamiento para la VM
- Otra máquina o VM con SMB para storage de archivos (Debian con Samba, TrueNAS, Synology, etc.)

### Software

- Proxmox VE 8.x o 9.x
- Acceso de root al host Proxmox por SSH
- Cuenta en [console.anthropic.com](https://console.anthropic.com) con API key
- App ntfy en iPhone (gratuita en App Store)
- Mac, Windows o Linux con cliente SMB para subir archivos

### Conocimientos previos

- Comandos básicos de Linux (cd, ls, nano, sudo)
- Conceptos básicos de redes (IP, MAC, DHCP)
- Cómo conectarte por SSH

---

## Parte 1 — Preparación del host Proxmox

### 1.1 — Habilitar IOMMU

Editá el archivo de GRUB:

```bash
nano /etc/default/grub
```

Buscá la línea `GRUB_CMDLINE_LINUX_DEFAULT` y agregá los parámetros según tu CPU:

**Para AMD:**
```
GRUB_CMDLINE_LINUX_DEFAULT="quiet amd_iommu=on iommu=pt video=efifb:off"
```

**Para Intel:**
```
GRUB_CMDLINE_LINUX_DEFAULT="quiet intel_iommu=on iommu=pt video=efifb:off"
```

Actualizar GRUB y reiniciar:

```bash
update-grub
reboot
```

Verificar después del reboot:

```bash
dmesg | grep -e DMAR -e IOMMU
```

Tenés que ver mensajes que digan "IOMMU enabled" o "DMAR: IOMMU enabled".

### 1.2 — Identificar tu GPU NVIDIA

```bash
lspci -nnk | grep -A 3 -i nvidia
```

Anotá:
- Bus ID (ej: `08:00.0` para video, `08:00.1` para audio HDMI)
- Device IDs entre corchetes (ej: `[10de:1c82]` y `[10de:0fb9]`)

### 1.3 — Configurar vfio-pci para passthrough

Crear archivo de configuración para vfio:

```bash
nano /etc/modprobe.d/vfio.conf
```

Pegar (reemplazá los IDs con los tuyos):

```
options vfio-pci ids=10de:1c82,10de:0fb9 disable_vga=1
```

Blacklist de drivers NVIDIA en el host (porque la GPU se pasa a VMs):

```bash
nano /etc/modprobe.d/blacklist-nvidia.conf
```

Pegar:

```
blacklist nouveau
blacklist nvidia
blacklist nvidia_drm
blacklist nvidia_modeset
```

Aplicar cambios y reiniciar:

```bash
update-initramfs -u
reboot
```

Verificar que la GPU usa vfio-pci después del reboot:

```bash
lspci -nnk | grep -A 3 -i nvidia
```

Tenés que ver: `Kernel driver in use: vfio-pci`.

---

## Parte 2 — Crear la VM con GPU passthrough

### 2.1 — Descargar ISO de Ubuntu

Desde la web de Proxmox: `https://ip-proxmox:8006`

1. Ir al storage `local`
2. Pestaña ISO Images
3. Download from URL: `https://releases.ubuntu.com/24.04/ubuntu-24.04.x-live-server-amd64.iso`

### 2.2 — Crear la VM

Click derecho en el nodo del Proxmox → Create VM

**Pestaña General:**
- VM ID: el que prefieras (ej: 205)
- Name: `whisper`
- Start at boot: NO (vamos a usar WoL manual)

**Pestaña OS:**
- ISO image: el de Ubuntu 24.04 Server
- Type: Linux, Version: 6.x

**Pestaña System:**
- Machine: i440fx (probado)
- BIOS: SeaBIOS
- SCSI Controller: VirtIO SCSI single
- Qemu Agent: ✅

**Pestaña Disks:**
- Storage: tu storage preferido
- Disk size: 60 GB
- IO thread: ✅

**Pestaña CPU:**
- Sockets: 1
- Cores: 4
- Type: x86-64-v2-AES (compatible y suficiente)

**Pestaña Memory:**
- 8192 MiB (8 GB)

**Pestaña Network:**
- Bridge: vmbr0
- Model: VirtIO

**Confirm:** NO marcar "Start after created" todavía.

### 2.3 — Agregar la GPU a la VM

1. Click en la VM recién creada → Hardware
2. Add → PCI Device
3. Device: seleccionar el bus de tu GPU (ej: `0000:08:00`)
4. All Functions: ✅ (esto pasa video + audio HDMI)
5. Primary GPU: NO
6. PCI-Express: NO
7. ROM-Bar: ✅
8. Add

### 2.4 — Verificar configuración

Desde SSH:

```bash
qm config 205
```

Tenés que ver `hostpci0: 0000:08:00` (con el bus de tu GPU).

### 2.5 — Iniciar VM e instalar Ubuntu

Click en Start → Console.

Instalación estándar de Ubuntu Server:

- **Layout teclado**: el que uses
- **Network**: DHCP (después podemos hacer reserva)
- **Profile**:
  - Server name: `whisper`
  - Username: el que prefieras (la guía asume `hefes`)
  - Password: una segura
- **SSH Setup**: ✅ Install OpenSSH server
- **Featured snaps**: NO seleccionar nada
- Reboot al terminar

Antes del reboot post-instalación, desmontar el ISO:
- Hardware → CD/DVD → Edit → "Do not use any media"

### 2.6 — Configurar Wake-on-LAN

Esto permite prender la VM remotamente.

Por web de Proxmox: VM → Options → Wake On LAN: editar y marcar.

Anotá la MAC address de la VM (visible en Network → eth interface).

Desde tu Mac, podés instalar `wakeonlan`:

```bash
brew install wakeonlan
wakeonlan BC:24:11:XX:XX:XX  # tu MAC
```

O en iPhone: apps como "Mocha WOL" o "Wake On Lan" funcionan bien.

---

## Parte 3 — Setup dentro de la VM

A partir de acá, los comandos son en la VM Ubuntu, conectándote por SSH:

```bash
ssh hefes@IP_DE_LA_VM  # IP que te dio DHCP
```

### 3.1 — Actualizar sistema e instalar dependencias

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y build-essential curl wget git ffmpeg pciutils gcc make cifs-utils
```

### 3.2 — Instalar drivers NVIDIA

Ver qué recomienda Ubuntu:

```bash
ubuntu-drivers devices
```

Vas a ver una lista. Para esta guía instalamos el 570 (compatible con CUDA 12.8):

```bash
sudo apt install -y nvidia-driver-570
sudo reboot
```

Después del reboot, verificar:

```bash
nvidia-smi
```

Tenés que ver la GPU detectada, driver version, CUDA version. Si no, ver [docs/TROUBLESHOOTING.md](TROUBLESHOOTING.md).

### 3.3 — Instalar uv (gestor de Python)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env
uv --version
```

### 3.4 — Clonar el proyecto

```bash
cd ~
git clone https://github.com/tuusuario/whisper-server.git
cd whisper-server
```

(O copiá los archivos manualmente si no usás git.)

### 3.5 — Instalar dependencias Python

```bash
uv sync
```

Esto descarga Python 3.11 gestionado por uv + todas las dependencias (~500 MB).

### 3.6 — Test rápido de GPU

```bash
uv run python -c "
from faster_whisper import WhisperModel
m = WhisperModel('tiny', device='cuda', compute_type='int8')
print('✅ GPU funcionando')
"
```

Si esto falla con `libcublas.so.12 not found`, NO te preocupes para `tiny`. Probá con `medium`:

```bash
uv run python -c "
from faster_whisper import WhisperModel
m = WhisperModel('medium', device='cuda', compute_type='int8')
print('✅ GPU funcionando con medium')
"
```

Si falla acá, hay que arreglarlo. Las librerías están en el venv pero LD_LIBRARY_PATH no las encuentra. Resolvemos en la sección 3.8 más abajo.

---

## Parte 4 — Configurar el fileserver SMB

Si ya tenés un fileserver SMB funcionando, saltá a la 4.4.

### 4.1 — Instalar Samba en otro Debian/Ubuntu

```bash
sudo apt install -y samba
```

### 4.2 — Crear el share

```bash
sudo mkdir -p /srv/transcripciones
sudo chown -R tuusuario:tugrupo /srv/transcripciones
sudo chmod 2775 /srv/transcripciones

cd /srv/transcripciones

# Crear estructura de contextos
for ctx in trabajo auditoria proyecto-final; do
    mkdir -p "$ctx"/{inbox,procesando,procesados,errores}
done
```

### 4.3 — Configurar Samba

Editar `/etc/samba/smb.conf` y agregar al final:

```ini
[transcripciones]
   path = /srv/transcripciones
   browseable = yes
   read only = no
   valid users = @tugrupo
   force group = tugrupo
   create mask = 0664
   directory mask = 2775
```

Crear password de Samba para tu usuario:

```bash
sudo smbpasswd -a tuusuario
```

Reiniciar Samba:

```bash
sudo systemctl restart smbd nmbd
```

### 4.4 — Montar el share desde la VM Whisper

Crear archivo de credenciales en la VM Whisper:

```bash
sudo nano /etc/samba/credentials-transcripciones
```

Contenido:

```
username=tuusuario
password=tu-password-samba
domain=WORKGROUP
```

Permisos restrictivos:

```bash
sudo chmod 600 /etc/samba/credentials-transcripciones
sudo chown root:root /etc/samba/credentials-transcripciones
```

Punto de montaje:

```bash
sudo mkdir -p /mnt/transcripciones
```

Identificar tu UID/GID:

```bash
id
```

Probar montaje manual (reemplazá `IP-FILESERVER` y los `uid`/`gid` con los tuyos):

```bash
sudo mount -t cifs //IP-FILESERVER/transcripciones /mnt/transcripciones \
  -o credentials=/etc/samba/credentials-transcripciones,uid=1000,gid=1000,iocharset=utf8,vers=3.0
ls /mnt/transcripciones
```

Si ves las 3 carpetas (`trabajo`, `auditoria`, `proyecto-final`), funcionó. Hacerlo persistente en `/etc/fstab`:

```bash
sudo nano /etc/fstab
```

Agregar al final (una sola línea):

```
//IP-FILESERVER/transcripciones  /mnt/transcripciones  cifs  credentials=/etc/samba/credentials-transcripciones,uid=1000,gid=1000,iocharset=utf8,vers=3.0,nofail,x-systemd.automount,_netdev,noatime  0  0
```

Probar:

```bash
sudo umount /mnt/transcripciones
sudo mount -a
ls /mnt/transcripciones
```

---

## Parte 5 — Configurar la aplicación

### 5.1 — Copiar y editar config

```bash
cd ~/whisper-server
cp config.yaml.example config.yaml
nano config.yaml
```

Editá los `path` de cada contexto y el `ntfy_topic` (elegí uno único y difícil de adivinar).

### 5.2 — Configurar API key de Claude

```bash
sudo cp whisper-server.env.example /etc/whisper-server.env
sudo nano /etc/whisper-server.env
```

Pegá tu API key real.

Permisos:

```bash
sudo chmod 640 /etc/whisper-server.env
sudo chown root:hefes /etc/whisper-server.env
```

### 5.3 — Configurar la app de ntfy

1. Bajá la app **ntfy** en tu iPhone (gratuita)
2. Suscribite al topic que pusiste en `config.yaml`
3. Probá:

```bash
cd ~/whisper-server
uv run python -c "
from notifier import notify_success
notify_success(
    topic='tu-topic-aqui',
    context_name='trabajo',
    audio_filename='test.mkv',
    elapsed_minutes=3.5,
)
"
```

Debería llegar al iPhone.

### 5.4 — Permitir shutdown sin password

El watcher hace `sudo shutdown` cuando hay inactividad. Permitir esto sin pedir password:

```bash
echo "$USER ALL=(ALL) NOPASSWD: /sbin/shutdown" | sudo tee /etc/sudoers.d/whisper-shutdown
```

Verificar:

```bash
sudo -n /sbin/shutdown --help | head -3
```

Debería mostrar el help sin pedir password.

---

## Parte 6 — Instalar como servicio systemd

### 6.1 — Copiar el unit file

Asegurate que el archivo `whisper-watcher.service` tenga las rutas correctas (las que estén en tu setup, ajustar `User`, `WorkingDirectory`, `Environment`, `ExecStart` si tu usuario o paths son diferentes).

```bash
sudo cp whisper-watcher.service /etc/systemd/system/
sudo systemctl daemon-reload
```

### 6.2 — Iniciar y testear

```bash
sudo systemctl start whisper-watcher.service
sudo systemctl status whisper-watcher.service
```

Tiene que decir `active (running)`.

Logs en vivo:

```bash
sudo journalctl -u whisper-watcher.service -f
```

### 6.3 — Habilitar arranque automático

```bash
sudo systemctl enable whisper-watcher.service
```

Ahora cuando arranque la VM, el servicio se inicia solo.

### 6.4 — Test end-to-end

1. Subí un archivo de audio al inbox de cualquier contexto (desde tu Mac via SMB).
2. Esperá 10-15 segundos.
3. Mirá los logs: deberías ver detección y procesamiento.
4. Cuando termine, deberías recibir notificación al iPhone.
5. El archivo + `.md` + `.transcript.txt` deberían estar en `procesados/YYYY-MM/`.

---

## Parte 7 — Validación final

### Ciclo completo de uso real

1. **Apagá la VM**: `sudo shutdown -h now`
2. **Prendé con WoL** desde tu Mac o iPhone
3. **Esperá ~60 segundos** que arranque Ubuntu + monte SMB + arranque el servicio
4. **Verificá** desde SSH:
   ```bash
   sudo systemctl is-active whisper-watcher.service
   ```
   Debería decir `active`.
5. **Subí archivos** al inbox, procesalos, esperá las notificaciones.
6. **Dejala sola** 15 min sin actividad. Debería apagarse sola, con notificación de shutdown.

Si pasa todo esto, el sistema está listo para producción.

---

## Próximos pasos

- Leer [docs/USAGE.md](USAGE.md) para entender el flujo diario.
- Leer [docs/CUSTOMIZATION.md](CUSTOMIZATION.md) para agregar más contextos o ajustar prompts.
- Si algo falla, ver [docs/TROUBLESHOOTING.md](TROUBLESHOOTING.md).
