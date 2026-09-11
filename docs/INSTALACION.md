# Instalación y operación

## Topología de red usada

| Equipo | Interfaz | Dirección |
|---|---|---|
| MacBook | Wi-Fi `en0` | Red universitaria 802.1X |
| MacBook | USB Ethernet `en17` | `10.42.0.1/24` |
| Jetson | Ethernet `eth0` | `10.42.0.2/24` |

La puerta de enlace de la Jetson es `10.42.0.1`. El NAT manual de PF evita la
limitación de la interfaz gráfica de macOS al compartir una conexión 802.1X.

## NAT en macOS

Verifica siempre que Wi-Fi y USB Ethernet continúen siendo `en0` y `en17`:

```zsh
networksetup -listallhardwareports
route -n get default
```

Instalación inicial:

```zsh
sudo ./mac_nat/setup-mac-nat.sh
```

Después de reconectar el adaptador:

```zsh
networksetup -setmanual 'USB 10/100 LAN' 10.42.0.1 255.255.255.0
sudo launchctl kickstart -k system/com.pap.jetson-nat
```

Desinstalación y restauración de PF:

```zsh
sudo ./mac_nat/uninstall-mac-nat.sh
```

## SSH

```zsh
ssh -i "$HOME/.ssh/id_ed25519_jetson_pap" \
  -o IdentitiesOnly=yes ulisex@10.42.0.2
```

La llave privada nunca se almacena en este repositorio.

## Configuración Ethernet de la Jetson

```bash
sudo nmcli connection add type ethernet ifname eth0 con-name mac-nat \
  ipv4.method manual ipv4.addresses 10.42.0.2/24 \
  ipv4.gateway 10.42.0.1 \
  ipv4.dns "148.201.3.10 148.201.3.12 8.8.8.8 1.1.1.1" \
  ipv6.method disabled connection.autoconnect yes
sudo nmcli connection up mac-nat
```

La Jetson pierde la fecha al desconectarse completamente. Desde la Mac:

```zsh
scp -i "$HOME/.ssh/id_ed25519_jetson_pap" \
  jetson_setup/configure-network-time.sh ulisex@10.42.0.2:/tmp/
ssh -i "$HOME/.ssh/id_ed25519_jetson_pap" ulisex@10.42.0.2 \
  "bash /tmp/configure-network-time.sh '$(date -u '+%Y-%m-%d %H:%M:%S')'"
```

## Modo PAP del robot

En la Jetson, el instalador copia unidades systemd y conserva el software
original de HiWonder:

```bash
sudo ./jetson_setup/pap_robot/install-pap-robot.sh
```

Comprobaciones sin movimiento:

```bash
systemctl is-active pap-robot-core pap-yolo pap-jetauto-bridge ollama
systemctl --user is-active openclaw-gateway
jetautoctl status
jetautoctl stop
```

Para habilitar movimiento durante dos minutos, únicamente con el piso libre:

```bash
jetautoctl arm --seconds 120
jetautoctl move 0.25
jetautoctl turn 90
jetautoctl disarm
```

Para restaurar el arranque completo de fábrica:

```bash
sudo /opt/pap-robot/restore-hiwonder-factory.sh
```

## Ollama y OpenClaw

Modelo configurado:

```bash
ollama list
ollama run qwen3:1.7b
```

El gateway de OpenClaw se ejecuta como servicio de usuario y usa solamente la
API local de Ollama. La prueba sin Internet está en
`jetson_setup/test-openclaw-offline.sh`.

## Voz local

El servicio arranca automáticamente y no requiere Internet:

```bash
systemctl status pap-voice.service
sudo journalctl -u pap-voice.service -f
```

Instalación reproducible (requiere Internet únicamente para descargar Vosk la
primera vez):

```bash
sudo ./jetson_setup/pap_voice/install-pap-voice.sh
openclaw config set tools.alsoAllow '["exec"]' --strict-json
openclaw approvals allowlist add --agent main --gateway /usr/local/bin/jetautoctl
systemctl --user restart openclaw-gateway.service
sudo systemctl start pap-voice.service
```

Di “Hola robot, qué ves”. También puedes decir “Hola robot”, esperar “Te
escucho” y formular una pregunta. `alto` o `detente` ejecutan el paro directo.
Las órdenes de movimiento exigen LiDAR, odometría y un armado manual previo.

## Telegram

Telegram sí necesita que la Jetson tenga salida a Internet. Crea un bot con
`@BotFather` y `/newbot`; después, en la Jetson, ejecuta:

```bash
bash ~/configure-telegram.sh
```

El instalador guarda el token en un archivo local con permisos `0600`, activa
long polling y mantiene la política privada en `pairing`. Tras enviar un mensaje
al bot:

```bash
openclaw pairing list telegram
openclaw pairing approve telegram CODIGO
```

El token no debe compartirse en capturas ni almacenarse en Git.

El despliegue final usa `pap-telegram.service` en lugar del polling genérico de
OpenClaw. Las órdenes de hardware se interpretan de forma determinista y las
preguntas generales se delegan a Ollama:

```bash
systemctl status pap-telegram.service
jetautoctl map-status
jetautoctl map-save
```

El bot acepta únicamente los identificadores enumerados en el archivo privado
`/etc/pap-robot/telegram.env`.

## Segundo adaptador Wi-Fi

El módulo interno conserva el punto de acceso HiWonder en `wlan0`. El Edimax
EW-7611ULB usa RTL8723BU y necesita un módulo adicional porque NVIDIA deshabilitó
`CONFIG_RTL8XXXU` en este kernel. Para instalar la revisión validada:

```bash
sudo ./jetson_setup/wifi/install-edimax-ew7611ulb.sh
nmcli device status
```

El segundo dispositivo aparece como `wlan1`. El módulo se recompila después de
cada cambio de kernel; no reutilices el `.ko` con una versión de kernel distinta.

Para conectarlo a `ITESO Segura` mediante PEAP/MSCHAPv2 sin mostrar la
contraseña:

```bash
bash ~/configure-iteso-wifi.sh
```

La red institucional no publica el nombre de su servidor RADIUS. Solicítalo al
Escritorio de Servicios Informáticos para fijar `802-1x.domain-suffix-match` y
evitar entregar credenciales a un punto de acceso falso.

## Batería

La última lectura observada fue `9537`, interpretada provisionalmente como
9.537 V. No debe probarse movimiento hasta verificar el tipo de batería, su
voltaje cargado y el umbral recomendado por HiWonder.
