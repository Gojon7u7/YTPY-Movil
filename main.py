import os
import sys
import threading
from collections import deque
import flet as ft


def obtener_directorio_datos() -> str:
    ruta_flet = os.environ.get("FLET_APP_STORAGE_DATA")
    if ruta_flet:
        os.makedirs(ruta_flet, exist_ok=True)
        return ruta_flet
    return os.path.dirname(os.path.abspath(__file__))


def configurar_librerias_autoactualizables(ruta_datos: str):
    ruta_lib = os.path.join(ruta_datos, "herramientas", "librerias")
    os.makedirs(ruta_lib, exist_ok=True)
    if ruta_lib not in sys.path:
        sys.path.insert(0, ruta_lib)


def main(pagina: ft.Page):
    ruta_datos = obtener_directorio_datos()
    configurar_librerias_autoactualizables(ruta_datos)

    from modulos.motor_descarga import MotorDescargaMovil
    from modulos.gestor_actualizaciones import GestorActualizacionesMovil
    from modulos.vistas_cola import (
        construir_vista_cola_playlists,
        construir_vista_cola_videos,
    )

    motor = MotorDescargaMovil(ruta_datos)

    pagina.title = "YTPY Studio Mobile"
    pagina.theme_mode = ft.ThemeMode.DARK
    pagina.bgcolor = "#0f0f14"
    pagina.padding = 16
    pagina.scroll = ft.ScrollMode.ADAPTIVE
    pagina.window.width = 420
    pagina.window.height = 820

    # Soporte opcional de PermissionHandler para Android 9 si está presente en el build
    gestor_permisos = None
    if hasattr(ft, "PermissionHandler"):
        try:
            gestor_permisos = ft.PermissionHandler()
            pagina.overlay.append(gestor_permisos)
        except Exception:
            gestor_permisos = None

    estado_app = {
        "datos_video": None,
        "modo_formato": "MP4",
    }

    cola_tareas = deque()
    lock_cola = threading.Lock()
    estado_cola = {"procesando": False}

    calidades_mp3 = {
        "320 kbps (Máxima calidad)": "320",
        "256 kbps (Alta calidad)": "256",
        "192 kbps (Estándar)": "192",
        "128 kbps (Ligero)": "128",
    }

    def actualizar_en_segundo_plano():
        try:
            gestor = GestorActualizacionesMovil(ruta_datos)
            gestor.verificar_y_actualizar_silenciosamente()
        except Exception:
            pass

    threading.Thread(target=actualizar_en_segundo_plano, daemon=True).start()

    # =========================================================================
    # MODAL DE COOKIES
    # =========================================================================
    campo_cookies = ft.TextField(
        multiline=True,
        min_lines=5,
        max_lines=8,
        hint_text="Pega aquí el contenido de tu archivo cookies.txt (formato Netscape)...",
        text_size=12,
        bgcolor="#101017",
        border_color="#2e2e42",
    )

    def guardar_cookies_modal(e):
        motor.guardar_cookies_texto(campo_cookies.value or "")
        dialogo_cookies.open = False
        texto_estado.value = "Cookies guardadas correctamente."
        texto_estado.color = "#2a9d8f"
        pagina.update()

    dialogo_cookies = ft.AlertDialog(
        title=ft.Text("Escudo Anti-Bloqueo (Cookies)", size=18, weight=ft.FontWeight.BOLD),
        content=campo_cookies,
        actions=[
            ft.TextButton("Cancelar", on_click=lambda _: setattr(dialogo_cookies, 'open', False) or pagina.update()),
            ft.ElevatedButton("Guardar Cookies", bgcolor="#2a9d8f", color="#ffffff", on_click=guardar_cookies_modal),
        ],
    )
    pagina.overlay.append(dialogo_cookies)

    # =========================================================================
    # AVISO DE PERMISO DE ALMACENAMIENTO (ANDROID 9)
    # =========================================================================
    def verificar_permiso_almacenamiento(e=None):
        if gestor_permisos is not None and hasattr(ft, "PermissionType"):
            try:
                gestor_permisos.request_permission(ft.PermissionType.STORAGE)
            except Exception:
                pass

        nueva_ruta = motor.actualizar_carpeta_descargas()
        texto_ruta_guardado.value = f"Carpeta destino: {nueva_ruta}"
        banner_permiso.visible = motor.permiso_almacenamiento_faltante

        if not motor.permiso_almacenamiento_faltante:
            texto_estado.value = "Acceso a Download/YTPY activado."
            texto_estado.color = "#2a9d8f"
        else:
            texto_estado.value = "Activa el permiso de Almacenamiento en Ajustes de la app y pulsa Verificar."
            texto_estado.color = "#e9c46a"
        pagina.update()

    banner_permiso = ft.Container(
        bgcolor="#2b2114",
        border=ft.border.all(1, "#e9c46a"),
        border_radius=12,
        padding=12,
        visible=motor.permiso_almacenamiento_faltante,
        content=ft.Column(
            spacing=8,
            controls=[
                ft.Text(
                    "Permiso de almacenamiento requerido para guardar en Download/YTPY. "
                    "Si estás en Android 9, habilita Almacenamiento en Ajustes de la app y pulsa Verificar.",
                    size=12,
                    color="#f4e2b8",
                ),
                ft.ElevatedButton(
                    text="Solicitar / Verificar permiso",
                    bgcolor="#e9c46a",
                    color="#12121a",
                    height=36,
                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
                    on_click=verificar_permiso_almacenamiento,
                ),
            ],
        ),
    )

    # =========================================================================
    # CONTROLES DE LA PANTALLA PRINCIPAL
    # =========================================================================
    encabezado = ft.Row(
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        controls=[
            ft.Column(
                spacing=2,
                controls=[
                    ft.Text("YTPY Studio", size=26, weight=ft.FontWeight.BOLD, color="#ffffff"),
                    ft.Text("Videos y Playlists • MP4 / MP3 / FLAC", size=12, color="#8a8a9e"),
                ],
            ),
            ft.IconButton(
                icon=ft.icons.SHIELD_OUTLINED,
                icon_color="#3a86ff",
                tooltip="Configurar Cookies",
                on_click=lambda _: setattr(dialogo_cookies, 'open', True) or pagina.update(),
            ),
        ],
    )

    entrada_url = ft.TextField(
        hint_text="Pega el enlace de YouTube aquí...",
        bgcolor="#101017",
        border_color="#2e2e42",
        border_radius=10,
        text_size=14,
        expand=True,
        content_padding=ft.padding.symmetric(horizontal=14, vertical=12),
    )

    async def pegar_portapapeles(e):
        texto = await pagina.get_clipboard_async()
        if texto:
            entrada_url.value = texto.strip()
            pagina.update()

    boton_pegar = ft.ElevatedButton(
        text="Pegar",
        bgcolor="#262638",
        color="#ffffff",
        height=46,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
        on_click=pegar_portapapeles,
    )

    boton_analizar = ft.ElevatedButton(
        text="Analizar Video",
        bgcolor="#e63946",
        color="#ffffff",
        height=46,
        width=400,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
    )

    texto_badge_cola = ft.Text("", size=12, weight=ft.FontWeight.BOLD, color="#3a86ff", visible=False)

    imagen_miniatura = ft.Image(
        src="https://via.placeholder.com/320x180.png?text=YTPY",
        width=360,
        height=180,
        fit=ft.ImageFit.COVER,
        border_radius=10,
        visible=False,
    )

    placeholder_miniatura = ft.Container(
        width=360,
        height=160,
        bgcolor="#101017",
        border_radius=10,
        alignment=ft.alignment.center,
        content=ft.Text("Vista previa del video", color="#555568", size=13),
    )

    texto_titulo_video = ft.Text(
        "Esperando enlace de YouTube...",
        size=15,
        weight=ft.FontWeight.BOLD,
        color="#e0e0e0",
        max_lines=2,
        overflow=ft.TextOverflow.ELLIPSIS,
    )

    texto_metadatos = ft.Text(
        "Canal: ---   |   Duración: --:--",
        size=12,
        color="#8a8a9e",
    )

    menu_calidades = ft.Dropdown(
        label="Resolución / Calidad original",
        bgcolor="#101017",
        border_color="#2e2e42",
        border_radius=10,
        disabled=True,
        options=[ft.dropdown.Option(key="Analiza un video primero", text="Analiza un video primero")],
        value="Analiza un video primero",
    )

    boton_descargar = ft.ElevatedButton(
        text="Descargar Video en MP4",
        bgcolor="#2a9d8f",
        color="#ffffff",
        height=48,
        width=400,
        disabled=True,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
    )

    def cambiar_formato(modo: str):
        estado_app["modo_formato"] = modo
        btn_mp4.bgcolor = "#3a86ff" if modo == "MP4" else "#20202e"
        btn_mp3.bgcolor = "#3a86ff" if modo == "MP3" else "#20202e"
        btn_flac.bgcolor = "#8338ec" if modo == "FLAC" else "#20202e"

        if not estado_app["datos_video"]:
            pagina.update()
            return

        menu_calidades.value = None

        if modo == "MP4":
            etiquetas = estado_app["datos_video"].get("lista_etiquetas", [])
            menu_calidades.label = f"Resolución original ({len(etiquetas)} disponibles)"
            menu_calidades.options = [ft.dropdown.Option(key=et, text=et) for et in etiquetas]
            menu_calidades.value = etiquetas[0] if etiquetas else None
            boton_descargar.text = "Descargar Video en MP4"
            boton_descargar.bgcolor = "#2a9d8f"
            barra_progreso.color = "#2a9d8f"

        elif modo == "MP3":
            opciones = list(calidades_mp3.keys())
            menu_calidades.label = "Calidad de audio MP3"
            menu_calidades.options = [ft.dropdown.Option(key=op, text=op) for op in opciones]
            menu_calidades.value = opciones[0]
            boton_descargar.text = "Descargar Audio en MP3"
            boton_descargar.bgcolor = "#3a86ff"
            barra_progreso.color = "#3a86ff"

        else:
            texto_flac = "FLAC Sin Pérdida (Lossless)"
            menu_calidades.label = "Calidad de estudio"
            menu_calidades.options = [ft.dropdown.Option(key=texto_flac, text=texto_flac)]
            menu_calidades.value = texto_flac
            boton_descargar.text = "Descargar Audio en FLAC"
            boton_descargar.bgcolor = "#8338ec"
            barra_progreso.color = "#8338ec"

        menu_calidades.update()
        pagina.update()

    btn_mp4 = ft.ElevatedButton("Video MP4", bgcolor="#3a86ff", color="#ffffff", expand=True, on_click=lambda _: cambiar_formato("MP4"))
    btn_mp3 = ft.ElevatedButton("Audio MP3", bgcolor="#20202e", color="#ffffff", expand=True, on_click=lambda _: cambiar_formato("MP3"))
    btn_flac = ft.ElevatedButton("Audio FLAC", bgcolor="#20202e", color="#ffffff", expand=True, on_click=lambda _: cambiar_formato("FLAC"))
    fila_formatos = ft.Row(controls=[btn_mp4, btn_mp3, btn_flac], spacing=8)

    texto_estado = ft.Text("Listo para comenzar.", size=13, weight=ft.FontWeight.BOLD, color="#a8dadc")
    texto_estadisticas = ft.Text("0% • Velocidad: --- • ETA: --:--", size=11, color="#8a8a9e")
    barra_progreso = ft.ProgressBar(value=0.0, bgcolor="#101017", color="#2a9d8f", height=10, border_radius=5)
    texto_ruta_guardado = ft.Text(f"Carpeta destino: {motor.ruta_descargas}", size=11, color="#6c6c80")

    # =========================================================================
    # MOTOR DE COLA SECUENCIAL EN SEGUNDO PLANO
    # =========================================================================
    def actualizar_badge(pendientes: int):
        if pendientes > 0:
            texto_badge_cola.value = f"En cola: {pendientes} pendiente(s)"
            texto_badge_cola.visible = True
        else:
            texto_badge_cola.value = ""
            texto_badge_cola.visible = False

    def bloquear_controles_individuales(bloquear: bool):
        boton_analizar.disabled = bloquear
        if bloquear:
            boton_descargar.disabled = True
            menu_calidades.disabled = True
        elif estado_app["datos_video"]:
            boton_descargar.disabled = False
            menu_calidades.disabled = False
            cambiar_formato(estado_app["modo_formato"])

    def agregar_tareas_a_cola(nuevas_tareas: list[dict]):
        if not nuevas_tareas:
            return

        arrancar_hilo = False
        with lock_cola:
            for t in nuevas_tareas:
                cola_tareas.append(t)
            pendientes = len(cola_tareas)
            if not estado_cola["procesando"]:
                estado_cola["procesando"] = True
                arrancar_hilo = True

        actualizar_badge(pendientes)

        if arrancar_hilo:
            bloquear_controles_individuales(True)
            pagina.update()
            threading.Thread(target=trabajador_cola, daemon=True).start()
        else:
            texto_estado.value = f"Se añadieron {len(nuevas_tareas)} tarea(s) a la cola."
            texto_estado.color = "#3a86ff"
            pagina.update()

    def trabajador_cola():
        completadas = 0
        ultima_ruta = motor.ruta_descargas
        ultimo_error = None

        while True:
            with lock_cola:
                if not cola_tareas:
                    estado_cola["procesando"] = False
                    break
                tarea = cola_tareas.popleft()
                restantes = len(cola_tareas)

            actualizar_badge(restantes)
            tipo = tarea["tipo"]
            modo = tarea["modo_formato"]
            calidad = tarea["calidad"]

            barra_progreso.color = "#2a9d8f" if modo == "MP4" else ("#3a86ff" if modo == "MP3" else "#8338ec")
            barra_progreso.value = 0.0

            resultado = {"ok": False, "ruta": motor.ruta_descargas, "error": None}

            def cb_prog(porcentaje, velocidad, eta, mensaje):
                barra_progreso.value = porcentaje
                texto_estado.value = mensaje
                texto_estado.color = "#a8dadc"
                texto_estadisticas.value = f"{int(porcentaje * 100)}% • Vel: {velocidad} • ETA: {eta}"
                pagina.update()

            def cb_ok(ruta_final):
                resultado["ok"] = True
                resultado["ruta"] = ruta_final

            def cb_err(msg_err):
                resultado["error"] = msg_err

            if tipo == "playlist":
                if tarea.get("urls") is None:
                    texto_estado.value = "Analizando siguiente playlist en cola..."
                    texto_estado.color = "#a8dadc"
                    barra_progreso.value = None
                    pagina.update()
                    try:
                        info_pl = motor.obtener_informacion_video(tarea["url"], modo_playlist=True)
                        tarea["titulo"] = info_pl["titulo"]
                        tarea["urls"] = [e["url"] for e in info_pl["entradas"]]
                    except Exception as err_pl:
                        ultimo_error = str(err_pl)
                        continue

                titulo_pl = tarea["titulo"]
                urls_pl = tarea["urls"]
                texto_titulo_video.value = f"[Playlist] {titulo_pl}"
                texto_metadatos.value = f"Elementos: {len(urls_pl)}   |   En cola: {restantes}"
                pagina.update()

                motor.descargar_multimedia(
                    tarea["url"],
                    modo,
                    calidad,
                    cb_prog,
                    cb_ok,
                    cb_err,
                    es_playlist=True,
                    nombre_playlist=titulo_pl,
                    lista_urls=urls_pl,
                    calidad_flexible=True,
                )
            else:
                titulo_vid = tarea.get("titulo") or tarea["url"]
                texto_titulo_video.value = titulo_vid
                texto_metadatos.value = f"Formato: {modo}   |   En cola: {restantes}"
                pagina.update()

                etiqueta_c = f"(restantes: {restantes})" if restantes > 0 else ""
                motor.descargar_multimedia(
                    tarea["url"],
                    modo,
                    calidad,
                    cb_prog,
                    cb_ok,
                    cb_err,
                    es_playlist=False,
                    calidad_flexible=bool(tarea.get("calidad_flexible", True)),
                    etiqueta_cola=etiqueta_c,
                )

            if resultado["ok"]:
                completadas += 1
                ultima_ruta = resultado["ruta"]
                texto_ruta_guardado.value = f"Carpeta destino: {ultima_ruta}"
                banner_permiso.visible = motor.permiso_almacenamiento_faltante
            else:
                ultimo_error = resultado["error"]

        actualizar_badge(0)
        bloquear_controles_individuales(False)

        if completadas > 0:
            barra_progreso.value = 1.0
            texto_estado.value = f"Descarga finalizada ({completadas} tarea(s))."
            texto_estado.color = "#2a9d8f"
            texto_estadisticas.value = "100% • Finalizado"
            texto_ruta_guardado.value = f"Guardado en: {ultima_ruta}"
        else:
            barra_progreso.value = 0.0
            texto_estado.value = f"Error: {str(ultimo_error or 'Fallo en la descarga')[:75]}"
            texto_estado.color = "#e63946"

        pagina.update()

    # =========================================================================
    # ANÁLISIS Y DESCARGA INDIVIDUAL
    # =========================================================================
    def iniciar_analisis(e):
        enlace = (entrada_url.value or "").strip()
        if not enlace:
            texto_estado.value = "Introduce un enlace válido de YouTube."
            texto_estado.color = "#e63946"
            pagina.update()
            return

        boton_analizar.disabled = True
        boton_analizar.text = "Analizando..."
        boton_descargar.disabled = True
        menu_calidades.disabled = True
        barra_progreso.value = None
        texto_estado.value = "Extrayendo metadatos y resoluciones del enlace..."
        texto_estado.color = "#a8dadc"
        pagina.update()

        def tarea_analisis():
            try:
                datos = motor.obtener_informacion_video(enlace, modo_playlist=False)
                estado_app["datos_video"] = datos

                texto_titulo_video.value = datos["titulo"]
                mins, segs = divmod(datos["duracion_segundos"] or 0, 60)
                texto_metadatos.value = f"Canal: {datos['autor']}   |   Duración: {int(mins):02d}:{int(segs):02d}"

                if datos["url_miniatura"]:
                    imagen_miniatura.src = datos["url_miniatura"]
                    imagen_miniatura.visible = True
                    placeholder_miniatura.visible = False

                menu_calidades.disabled = False
                boton_descargar.disabled = False
                cambiar_formato(estado_app["modo_formato"])

                cantidad = len(datos.get("lista_etiquetas", []))
                barra_progreso.value = 0.0
                texto_estado.value = f"Video cargado. Hay {cantidad} opciones de calidad disponibles."
                texto_estado.color = "#2a9d8f"
            except Exception as err:
                barra_progreso.value = 0.0
                texto_estado.value = f"Error al analizar: {str(err)[:65]}"
                texto_estado.color = "#e63946"
            finally:
                boton_analizar.disabled = False
                boton_analizar.text = "Analizar Video"
                pagina.update()

        threading.Thread(target=tarea_analisis, daemon=True).start()

    def iniciar_descarga(e):
        if not estado_app["datos_video"]:
            return

        enlace = estado_app["datos_video"].get("url_trabajo") or (entrada_url.value or "").strip()
        modo = estado_app["modo_formato"]
        seleccion = menu_calidades.value

        if modo == "MP4":
            mapa_res = estado_app["datos_video"]["resoluciones"]
            etiquetas = estado_app["datos_video"]["lista_etiquetas"]
            if seleccion in mapa_res:
                valor_calidad = mapa_res[seleccion]
            elif etiquetas:
                valor_calidad = mapa_res[etiquetas[0]]
            else:
                valor_calidad = 1080
        elif modo == "MP3":
            valor_calidad = calidades_mp3.get(seleccion, "320")
        else:
            valor_calidad = "0"

        agregar_tareas_a_cola([{
            "tipo": "video",
            "url": enlace,
            "titulo": estado_app["datos_video"].get("titulo", enlace),
            "modo_formato": modo,
            "calidad": valor_calidad,
            "etiqueta_calidad": seleccion,
            "calidad_flexible": False,
        }])

    boton_analizar.on_click = iniciar_analisis
    boton_descargar.on_click = iniciar_descarga

    # =========================================================================
    # NAVEGACIÓN ENTRE PANTALLAS (PRINCIPAL / PLAYLISTS / VIDEOS)
    # =========================================================================
    contenedor_pantalla = ft.SafeArea(content=ft.Container())

    def volver_a_principal():
        contenedor_pantalla.content = vista_principal
        pagina.update()

    def abrir_pantalla_playlists(e):
        contenedor_pantalla.content = construir_vista_cola_playlists(
            pagina, motor, estado_app["modo_formato"], volver_a_principal, agregar_tareas_a_cola
        )
        pagina.update()

    def abrir_pantalla_videos(e):
        contenedor_pantalla.content = construir_vista_cola_videos(
            pagina, motor, estado_app["modo_formato"], volver_a_principal, agregar_tareas_a_cola
        )
        pagina.update()

    boton_cola_playlists = ft.ElevatedButton(
        text="+ Playlists en cola",
        bgcolor="#232336",
        color="#e2e2f0",
        height=38,
        expand=True,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
        on_click=abrir_pantalla_playlists,
    )

    boton_cola_videos = ft.ElevatedButton(
        text="+ Videos en cola",
        bgcolor="#232336",
        color="#e2e2f0",
        height=38,
        expand=True,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
        on_click=abrir_pantalla_videos,
    )

    tarjeta_busqueda = ft.Container(
        bgcolor="#181822",
        border=ft.border.all(1, "#262636"),
        border_radius=14,
        padding=14,
        content=ft.Column(
            spacing=10,
            controls=[
                ft.Row(controls=[entrada_url, boton_pegar], spacing=8),
                boton_analizar,
                ft.Row(controls=[boton_cola_playlists, boton_cola_videos], spacing=8),
                texto_badge_cola,
            ],
        ),
    )

    tarjeta_central = ft.Container(
        bgcolor="#181822",
        border=ft.border.all(1, "#262636"),
        border_radius=14,
        padding=14,
        content=ft.Column(
            spacing=12,
            controls=[
                ft.Container(
                    alignment=ft.alignment.center,
                    content=ft.Column([placeholder_miniatura, imagen_miniatura]),
                ),
                texto_titulo_video,
                texto_metadatos,
                fila_formatos,
                menu_calidades,
                boton_descargar,
            ],
        ),
    )

    tarjeta_progreso = ft.Container(
        bgcolor="#181822",
        border=ft.border.all(1, "#262636"),
        border_radius=14,
        padding=14,
        content=ft.Column(
            spacing=8,
            controls=[
                texto_estado,
                barra_progreso,
                texto_estadisticas,
                texto_ruta_guardado,
            ],
        ),
    )

    vista_principal = ft.Column(
        spacing=12,
        controls=[encabezado, banner_permiso, tarjeta_busqueda, tarjeta_central, tarjeta_progreso],
    )

    contenedor_pantalla.content = vista_principal
    pagina.add(contenedor_pantalla)


if __name__ == "__main__":
    ft.app(target=main)
