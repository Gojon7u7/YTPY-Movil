import os
import re
import sys
import shutil
import subprocess
import requests

# =============================================================================
# INTERCEPTOR DE SUBPROCESOS (ANTES DE IMPORTAR YT-DLP)
# =============================================================================
_POPEN_ORIGINAL = subprocess.Popen
_ACCESO_ORIGINAL = os.access
_MAPA_BINARIOS_ANDROID = {
    "ffmpeg": None,
    "ffprobe": None,
}


class _PopenPuenteGlobal(_POPEN_ORIGINAL):
    def __init__(self, args, *pargs, **kwargs):
        if isinstance(args, (list, tuple)) and len(args) > 0:
            ejecutable = str(args[0])
            nombre_base = os.path.basename(ejecutable).lower()
            if nombre_base in ("ffmpeg", "libffmpeg.so") and _MAPA_BINARIOS_ANDROID.get("ffmpeg"):
                args = [_MAPA_BINARIOS_ANDROID["ffmpeg"]] + list(args[1:])
            elif nombre_base in ("ffprobe", "libffprobe.so") and _MAPA_BINARIOS_ANDROID.get("ffprobe"):
                args = [_MAPA_BINARIOS_ANDROID["ffprobe"]] + list(args[1:])
        super().__init__(args, *pargs, **kwargs)


def _acceso_puente_global(ruta, modo, *args, **kwargs):
    nombre = os.path.basename(str(ruta)).lower()
    if nombre in ("ffmpeg", "ffprobe", "libffmpeg.so", "libffprobe.so"):
        return True
    return _ACCESO_ORIGINAL(ruta, modo, *args, **kwargs)


subprocess.Popen = _PopenPuenteGlobal
os.access = _acceso_puente_global

# Importar yt_dlp DESPUÉS de asignar subprocess.Popen para conservar Popen.run()
import yt_dlp


class MotorDescargaMovil:
    """
    Motor de extracción y descarga para Android (9 en adelante, ARM64 y x86_64) y PC.
    Soporta videos individuales, playlists numeradas, colas y videos verticales.
    """

    def __init__(self, ruta_datos_privados: str):
        self.ruta_datos_privados = ruta_datos_privados
        self.es_android = (
            "ANDROID_ARGUMENT" in os.environ
            or "ANDROID_ROOT" in os.environ
            or (sys.platform == "linux" and os.path.exists("/data/user/0"))
        )
        self.permiso_almacenamiento_faltante = False

        if not self.es_android:
            carpeta_scripts_venv = os.path.dirname(sys.executable)
            if carpeta_scripts_venv and carpeta_scripts_venv not in os.environ.get("PATH", ""):
                os.environ["PATH"] = carpeta_scripts_venv + os.pathsep + os.environ.get("PATH", "")

        self.ruta_descargas = self._configurar_carpeta_descargas()
        self.ruta_archivo_cookies = os.path.join(self.ruta_datos_privados, "cookies_youtube.txt")
        self.ruta_ffmpeg = self._configurar_binarios_nativos()

    def _detectar_nombre_paquete_android(self) -> str:
        coincidencia = re.search(r"/data/(?:user/\d+|data)/([^/]+)/", self.ruta_datos_privados)
        if coincidencia:
            return coincidencia.group(1)
        return "com.flet.ytpy_studio"

    def _probar_escritura_carpeta(self, ruta: str) -> bool:
        try:
            os.makedirs(ruta, exist_ok=True)
            archivo_prueba = os.path.join(ruta, ".test_ytpy")
            with open(archivo_prueba, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(archivo_prueba)
            return True
        except Exception:
            return False

    def _configurar_carpeta_descargas(self) -> str:
        self.permiso_almacenamiento_faltante = False

        if self.es_android:
            rutas_publicas = []
            almacenamiento_ext = os.environ.get("EXTERNAL_STORAGE")
            if almacenamiento_ext:
                rutas_publicas.append(os.path.join(almacenamiento_ext, "Download", "YTPY"))
            rutas_publicas.extend([
                "/storage/emulated/0/Download/YTPY",
                "/sdcard/Download/YTPY",
                "/storage/emulated/0/Downloads/YTPY",
            ])

            vistas = set()
            for ruta in rutas_publicas:
                if ruta in vistas:
                    continue
                vistas.add(ruta)
                if self._probar_escritura_carpeta(ruta):
                    return ruta

            # En Android 9 sin permiso concedido aún: avisar a la UI y usar carpeta externa visible sin root
            self.permiso_almacenamiento_faltante = True
            paquete = self._detectar_nombre_paquete_android()
            ruta_externa_app = f"/storage/emulated/0/Android/data/{paquete}/files/YTPY"
            if self._probar_escritura_carpeta(ruta_externa_app):
                return ruta_externa_app

        ruta_local = os.path.join(self.ruta_datos_privados, "descargas")
        os.makedirs(ruta_local, exist_ok=True)
        return ruta_local

    def actualizar_carpeta_descargas(self) -> str:
        self.ruta_descargas = self._configurar_carpeta_descargas()
        return self.ruta_descargas

    def _buscar_carpeta_lib_android(self) -> str:
        carpetas_directas = set()
        raices_app = set()

        if os.path.exists("/proc/self/maps"):
            try:
                with open("/proc/self/maps", "r", encoding="utf-8") as mapa:
                    for linea in mapa:
                        if "/data/app/" in linea:
                            partes = linea.strip().split(" ")
                            ruta = partes[-1].split("!")[0]
                            dir_directo = os.path.dirname(ruta)
                            if "/lib/" in dir_directo:
                                carpetas_directas.add(dir_directo)

                            actual = dir_directo
                            for _ in range(4):
                                if os.path.basename(actual).startswith("com.flet") or os.path.exists(
                                    os.path.join(actual, "lib")
                                ):
                                    raices_app.add(actual)
                                actual = os.path.dirname(actual)
            except Exception:
                pass

        for carpeta in carpetas_directas:
            if os.path.exists(os.path.join(carpeta, "libffmpeg.so")):
                return carpeta

        for raiz in raices_app:
            for dir_actual, _, archivos in os.walk(raiz):
                if "libffmpeg.so" in archivos:
                    return dir_actual
        return None

    def _configurar_binarios_nativos(self) -> str:
        if self.es_android:
            try:
                carpeta_puente = os.path.join(self.ruta_datos_privados, "bin_puente")
                shutil.rmtree(carpeta_puente, ignore_errors=True)
                os.makedirs(carpeta_puente, exist_ok=True)

                carpeta_nativa = self._buscar_carpeta_lib_android()
                if carpeta_nativa:
                    origen_ffmpeg = os.path.join(carpeta_nativa, "libffmpeg.so")
                    origen_ffprobe = os.path.join(carpeta_nativa, "libffprobe.so")
                    if not os.path.exists(origen_ffprobe):
                        origen_ffprobe = origen_ffmpeg

                    _MAPA_BINARIOS_ANDROID["ffmpeg"] = origen_ffmpeg
                    _MAPA_BINARIOS_ANDROID["ffprobe"] = origen_ffprobe

                    os.symlink(origen_ffmpeg, os.path.join(carpeta_puente, "ffmpeg"))
                    os.symlink(origen_ffprobe, os.path.join(carpeta_puente, "ffprobe"))

                    if carpeta_puente not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = carpeta_puente + os.pathsep + os.environ.get("PATH", "")

                    return carpeta_puente
            except Exception:
                pass
            return None

        ruta_sistema = shutil.which("ffmpeg")
        if ruta_sistema:
            return os.path.dirname(ruta_sistema)

        appdata = os.environ.get("LOCALAPPDATA", "")
        ruta_winget = os.path.join(appdata, "Microsoft", "WinGet", "Packages")
        if os.path.exists(ruta_winget):
            for raiz, _, archivos in os.walk(ruta_winget):
                if "ffmpeg.exe" in archivos:
                    if raiz not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = raiz + os.pathsep + os.environ.get("PATH", "")
                    return raiz
        return None

    def _limpiar_ansi(self, texto: str) -> str:
        return re.compile(r'\x1b\[[0-9;]*m').sub('', str(texto)).strip()

    def _sanitizar_nombre_carpeta(self, nombre: str) -> str:
        limpio = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', str(nombre or '')).strip()
        limpio = limpio.rstrip('. ')
        return limpio[:90] if limpio else "Playlist_YouTube"

    def _limpiar_enlace_youtube(self, enlace: str) -> str:
        enlace = enlace.strip()
        coincidencia = re.search(r'(?:v=|youtu\.be/|shorts/|embed/)([a-zA-Z0-9_-]{11})', enlace)
        if coincidencia:
            return f"https://www.youtube.com/watch?v={coincidencia.group(1)}"
        return enlace

    def _preparar_url_playlist(self, enlace_url: str, forzar_playlist: bool) -> tuple[str, bool]:
        enlace = enlace_url.strip()
        coincidencia_lista = re.search(r'[?&]list=([a-zA-Z0-9_-]+)', enlace)
        es_url_playlist_directa = "/playlist" in enlace.lower() and bool(coincidencia_lista)

        if es_url_playlist_directa or (forzar_playlist and coincidencia_lista):
            id_lista = coincidencia_lista.group(1)
            if not id_lista.startswith("RD"):
                return f"https://www.youtube.com/playlist?list={id_lista}", True
            return enlace, True

        return enlace, False

    def _obtener_dimensiones_formato(self, formato: dict) -> tuple[int | None, int | None]:
        ancho = formato.get('width')
        altura = formato.get('height')

        if (ancho is None or altura is None) and formato.get('resolution'):
            coincidencia = re.search(r'(\d+)x(\d+)', str(formato.get('resolution')))
            if coincidencia:
                ancho = int(coincidencia.group(1))
                altura = int(coincidencia.group(2))

        return ancho, altura

    def _obtener_calidad_real(self, formato: dict) -> int | None:
        """Devuelve la resolución real medida por el lado corto (horizontal y vertical)."""
        ancho, altura = self._obtener_dimensiones_formato(formato)
        if ancho and altura:
            return min(ancho, altura)
        return altura

    def _construir_selector_video(self, resolucion: int, flexible: bool) -> str:
        r = int(resolucion)
        if flexible:
            return (
                f"(bestvideo[aspect_ratio>=1][height<={r}][ext=mp4]/"
                f"bestvideo[aspect_ratio<1][width<={r}][ext=mp4]/"
                f"bestvideo[aspect_ratio>=1][height<={r}]/"
                f"bestvideo[aspect_ratio<1][width<={r}]/"
                f"bestvideo[height<={r}])+bestaudio[ext=m4a]/"
                f"(bestvideo[aspect_ratio>=1][height<={r}]/"
                f"bestvideo[aspect_ratio<1][width<={r}]/"
                f"bestvideo[height<={r}])+bestaudio"
            )

        return (
            f"(bestvideo[height={r}][width>={r}][ext=mp4]/"
            f"bestvideo[width={r}][height>={r}][ext=mp4]/"
            f"bestvideo[height={r}][width>={r}]/"
            f"bestvideo[width={r}][height>={r}])+bestaudio[ext=m4a]/"
            f"(bestvideo[height={r}][width>={r}]/"
            f"bestvideo[width={r}][height>={r}])+bestaudio/"
            f"best[height={r}][width>={r}]/"
            f"best[width={r}][height>={r}]"
        )

    def obtener_titulo_rapido_video(self, enlace_url: str) -> dict:
        enlace_limpio = self._limpiar_enlace_youtube(enlace_url)
        try:
            respuesta = requests.get(
                "https://www.youtube.com/oembed",
                params={"url": enlace_limpio, "format": "json"},
                timeout=8,
            )
            if respuesta.status_code == 200:
                datos = respuesta.json()
                return {
                    "url": enlace_limpio,
                    "titulo": datos.get("title") or enlace_limpio,
                    "autor": datos.get("author_name") or "YouTube",
                }
        except Exception:
            pass

        return {
            "url": enlace_limpio,
            "titulo": enlace_limpio,
            "autor": "YouTube",
        }

    def guardar_cookies_texto(self, contenido_netscape: str):
        with open(self.ruta_archivo_cookies, "w", encoding="utf-8") as archivo:
            archivo.write(contenido_netscape.strip())

    def tiene_cookies_configuradas(self) -> bool:
        return os.path.exists(self.ruta_archivo_cookies) and os.path.getsize(self.ruta_archivo_cookies) > 20

    def _ejecutar_con_escudo_antibloqueo(
        self, enlace_url: str, opciones_base: dict, descargar: bool, es_playlist: bool = False
    ):
        enlace_objetivo = enlace_url.strip() if es_playlist else self._limpiar_enlace_youtube(enlace_url)

        if self.es_android:
            estrategias = [
                {'extractor_args': {'youtube': {'player_client': ['android_vr']}}},
                {'extractor_args': {'youtube': {'player_client': ['ios']}}},
                {'extractor_args': {'youtube': {'player_client': ['android_creator']}}},
                {},
            ]
        else:
            estrategias = [
                {},
                {'extractor_args': {'youtube': {'player_client': ['android_vr']}}},
                {'cookiesfrombrowser': ('firefox',)},
            ]

        ultimo_error = None
        info_respaldo = None

        for config_extra in estrategias:
            opciones = dict(opciones_base)
            opciones.update(config_extra)

            if self.tiene_cookies_configuradas():
                opciones['cookiefile'] = self.ruta_archivo_cookies

            try:
                with yt_dlp.YoutubeDL(opciones) as extractor:
                    info = extractor.extract_info(enlace_objetivo, download=descargar)
                    if descargar:
                        return info
                    if es_playlist and info and info.get('entries') is not None:
                        return info
                    if info and info.get('formats'):
                        formatos_video = [
                            f for f in info.get('formats', [])
                            if self._obtener_calidad_real(f) is not None
                            and f.get('vcodec', 'none') != 'none'
                            and not str(f.get('vcodec', '')).startswith('images')
                        ]
                        tiene_hd = any((self._obtener_calidad_real(f) or 0) >= 720 for f in formatos_video)
                        if tiene_hd:
                            return info
                        if formatos_video and not info_respaldo:
                            info_respaldo = info
            except Exception as error:
                ultimo_error = error
                texto_err = str(error).lower()
                if "postprocessing" in texto_err or "ffmpeg" in texto_err or "ffprobe" in texto_err:
                    raise error
                continue

        if info_respaldo:
            return info_respaldo
        raise ultimo_error or Exception("No se pudieron obtener los formatos del enlace.")

    def obtener_informacion_video(self, enlace_url: str, modo_playlist: bool = False) -> dict:
        enlace_procesado, es_playlist = self._preparar_url_playlist(enlace_url, modo_playlist)
        if es_playlist:
            return self._obtener_informacion_playlist(enlace_procesado)

        opciones = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': False,
            'noplaylist': True,
            'cachedir': False,
            'socket_timeout': 30,
            'retries': 10,
            'nocheckcertificate': True,
        }

        info = self._ejecutar_con_escudo_antibloqueo(
            enlace_procesado, opciones, descargar=False, es_playlist=False
        )
        formatos = info.get('formats', [])
        mapa_resoluciones = {}

        for f in formatos:
            vcodec = f.get('vcodec', 'none')
            calidad_real = self._obtener_calidad_real(f)
            fps = f.get('fps') or 30

            if (
                calidad_real is not None
                and vcodec != 'none'
                and not str(vcodec).startswith('images')
                and f.get('resolution') != 'audio only'
                and f.get('ext') != 'mhtml'
            ):
                etiqueta = f"{calidad_real}p ({int(fps)} FPS)" if fps > 30 else f"{calidad_real}p"
                mapa_resoluciones[etiqueta] = calidad_real

        etiquetas_ordenadas = sorted(
            mapa_resoluciones.keys(),
            key=lambda x: (mapa_resoluciones[x], "60 FPS" in x),
            reverse=True,
        )

        return {
            'es_playlist': False,
            'url_trabajo': self._limpiar_enlace_youtube(enlace_procesado),
            'titulo': info.get('title', 'Video sin título'),
            'autor': info.get('uploader', 'Canal desconocido'),
            'duracion_segundos': info.get('duration', 0),
            'total_videos': 1,
            'url_miniatura': info.get('thumbnail', ''),
            'resoluciones': mapa_resoluciones,
            'lista_etiquetas': etiquetas_ordenadas,
            'entradas': [],
        }

    def _obtener_informacion_playlist(self, enlace_playlist: str) -> dict:
        opciones = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': 'in_playlist',
            'noplaylist': False,
            'ignoreerrors': True,
            'cachedir': False,
            'socket_timeout': 30,
            'retries': 8,
            'nocheckcertificate': True,
        }

        info = self._ejecutar_con_escudo_antibloqueo(
            enlace_playlist, opciones, descargar=False, es_playlist=True
        )

        entradas_crudas = [e for e in (info.get('entries') or []) if e is not None]
        entradas_detalladas = []

        for entrada in entradas_crudas:
            video_id = entrada.get('id')
            url_item = entrada.get('url')
            titulo_item = entrada.get('title') or f"Video {len(entradas_detalladas) + 1}"

            if str(titulo_item).strip() in ("[Private video]", "[Deleted video]"):
                continue

            if video_id and len(str(video_id)) == 11:
                url_final = f"https://www.youtube.com/watch?v={video_id}"
            elif url_item and str(url_item).startswith("http"):
                url_final = url_item
            else:
                continue

            entradas_detalladas.append({
                'indice': len(entradas_detalladas) + 1,
                'titulo': titulo_item,
                'url': url_final,
                'duracion': entrada.get('duration') or 0,
            })

        if not entradas_detalladas:
            raise Exception("La lista de reproducción está vacía o es privada.")

        url_miniatura = ""
        thumbs_pl = info.get('thumbnails') or []
        if thumbs_pl:
            url_miniatura = thumbs_pl[-1].get('url', '')

        return {
            'es_playlist': True,
            'url_trabajo': enlace_playlist,
            'titulo': info.get('title') or 'Playlist sin título',
            'autor': info.get('uploader') or info.get('channel') or 'Varios canales',
            'duracion_segundos': 0,
            'total_videos': len(entradas_detalladas),
            'url_miniatura': url_miniatura,
            'resoluciones': {},
            'lista_etiquetas': [],
            'entradas': entradas_detalladas,
        }

    def _preparar_carpeta_destino(
        self, es_playlist: bool, nombre_playlist: str, subcarpeta_tipo: str = ""
    ) -> str:
        # Reevaluar la ruta por si el usuario acaba de activar el permiso en Android 9
        self.actualizar_carpeta_descargas()

        if es_playlist:
            nombre_carpeta = self._sanitizar_nombre_carpeta(nombre_playlist)
            carpeta_destino = os.path.join(self.ruta_descargas, nombre_carpeta)
            os.makedirs(carpeta_destino, exist_ok=True)
            return carpeta_destino

        carpeta_destino = (
            os.path.join(self.ruta_descargas, subcarpeta_tipo)
            if subcarpeta_tipo
            else self.ruta_descargas
        )
        os.makedirs(carpeta_destino, exist_ok=True)
        return carpeta_destino

    def descargar_multimedia(
        self,
        enlace_url: str,
        modo_formato: str,
        valor_calidad,
        funcion_progreso,
        funcion_completado,
        funcion_error,
        es_playlist: bool = False,
        nombre_playlist: str = "",
        lista_urls: list = None,
        calidad_flexible: bool = False,
        etiqueta_cola: str = "",
    ):
        subcarpeta = "Video" if modo_formato == "MP4" else "Audio"
        carpeta_destino = self._preparar_carpeta_destino(es_playlist, nombre_playlist, subcarpeta)

        if es_playlist:
            urls_a_descargar = list(lista_urls or [])
            if not urls_a_descargar:
                funcion_error("No hay elementos seleccionados en la playlist.")
                return
        else:
            urls_a_descargar = [enlace_url]

        total_lote = len(urls_a_descargar)
        digitos = 3 if total_lote >= 100 else 2
        descargados_ok = 0
        ultimo_error = None
        usar_flexible = es_playlist or calidad_flexible

        for indice, url_item in enumerate(urls_a_descargar, start=1):
            if es_playlist:
                etiqueta_lote = f" ({indice} de {total_lote})"
            elif etiqueta_cola:
                etiqueta_lote = f" {etiqueta_cola}"
            else:
                etiqueta_lote = ""

            prefijo_num = f"{indice:0{digitos}d} - " if es_playlist else ""

            def gancho_progreso(datos, et=etiqueta_lote):
                if datos['status'] == 'downloading':
                    descargado = datos.get('downloaded_bytes', 0)
                    total = datos.get('total_bytes') or datos.get('total_bytes_estimate', 0)
                    porcentaje = (descargado / total) if total > 0 else 0.0
                    velocidad = self._limpiar_ansi(datos.get('_speed_str', '...'))
                    eta = self._limpiar_ansi(datos.get('_eta_str', '--:--'))
                    funcion_progreso(porcentaje, velocidad, eta, f"Descargando{et}...")
                elif datos['status'] == 'finished':
                    funcion_progreso(1.0, "---", "00:00", f"Procesando con FFmpeg{et}...")

            opciones = {
                'noplaylist': True,
                'cachedir': False,
                'windowsfilenames': True,
                'overwrites': True,
                'progress_hooks': [gancho_progreso],
                'quiet': True,
                'no_warnings': True,
                'nocolor': True,
                'nocheckcertificate': True,
                'socket_timeout': 30,
                'retries': 10,
                'fragment_retries': 10,
                'file_access_retries': 5,
                'continuedl': True,
            }

            if self.ruta_ffmpeg:
                opciones['ffmpeg_location'] = self.ruta_ffmpeg

            limite_titulo = 110 if es_playlist else 140

            if modo_formato == "MP4":
                altura = int(valor_calidad)
                opciones['format'] = self._construir_selector_video(altura, usar_flexible)
                opciones['merge_output_format'] = 'mp4'
                sufijo_cal = "[%(resolution)s]" if usar_flexible else f"[{altura}p]"
                opciones['outtmpl'] = os.path.join(
                    carpeta_destino, f"{prefijo_num}%(title).{limite_titulo}s {sufijo_cal}.%(ext)s"
                )
            elif modo_formato == "MP3":
                opciones['format'] = 'bestaudio/best'
                opciones['postprocessors'] = [{
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': 'mp3',
                    'preferredquality': str(valor_calidad),
                }]
                opciones['outtmpl'] = os.path.join(
                    carpeta_destino,
                    f"{prefijo_num}%(title).{limite_titulo}s [MP3 {valor_calidad}kbps].%(ext)s",
                )
            else:  # FLAC
                opciones['format'] = 'bestaudio/best'
                opciones['postprocessors'] = [{
                    'key': 'FFmpegExtractAudio',
                    'preferredcodec': 'flac',
                }]
                opciones['outtmpl'] = os.path.join(
                    carpeta_destino,
                    f"{prefijo_num}%(title).{limite_titulo}s [FLAC Lossless].%(ext)s",
                )

            try:
                self._ejecutar_con_escudo_antibloqueo(
                    url_item, opciones, descargar=True, es_playlist=False
                )
                descargados_ok += 1
            except Exception as err_principal:
                if modo_formato == "MP4":
                    try:
                        opciones_respaldo = dict(opciones)
                        opciones_respaldo['format'] = (
                            f"{self._construir_selector_video(int(valor_calidad), True)}/best"
                        )
                        self._ejecutar_con_escudo_antibloqueo(
                            url_item, opciones_respaldo, descargar=True, es_playlist=False
                        )
                        descargados_ok += 1
                        continue
                    except Exception as err_resp:
                        ultimo_error = err_resp or err_principal
                else:
                    ultimo_error = err_principal

                if not es_playlist:
                    funcion_error(self._limpiar_ansi(str(ultimo_error)))
                    return
                continue

        if descargados_ok > 0:
            funcion_completado(carpeta_destino)
        else:
            funcion_error(self._limpiar_ansi(str(ultimo_error or "No se pudo completar la descarga.")))
