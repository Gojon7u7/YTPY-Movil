import threading
import flet as ft


CALIDADES_VIDEO_LOTE = {
    "1080p (Full HD máx.)": 1080,
    "2160p (4K máx.)": 2160,
    "1440p (2K máx.)": 1440,
    "720p (HD máx.)": 720,
    "480p (Estándar máx.)": 480,
    "360p (Ligero máx.)": 360,
}

CALIDADES_MP3_LOTE = {
    "320 kbps (Máxima calidad)": "320",
    "256 kbps (Alta calidad)": "256",
    "192 kbps (Estándar)": "192",
    "128 kbps (Ligero)": "128",
}

TEXTO_FLAC = "FLAC Sin Pérdida (Lossless)"


def _extraer_enlaces_unicos(texto: str) -> list[str]:
    vistas = set()
    salida = []
    for linea in (texto or "").splitlines():
        url = linea.strip()
        if url and url.startswith("http") and url not in vistas:
            vistas.add(url)
            salida.append(url)
    return salida


def _opciones_calidad_para(modo: str) -> list[str]:
    if modo == "MP4":
        return list(CALIDADES_VIDEO_LOTE.keys())
    if modo == "MP3":
        return list(CALIDADES_MP3_LOTE.keys())
    return [TEXTO_FLAC]


def _valor_calidad_para(modo: str, etiqueta: str):
    if modo == "MP4":
        return CALIDADES_VIDEO_LOTE.get(etiqueta, 1080)
    if modo == "MP3":
        return CALIDADES_MP3_LOTE.get(etiqueta, "320")
    return "0"


def construir_vista_cola_playlists(
    pagina: ft.Page, motor, modo_inicial: str, on_volver, on_encolar
) -> ft.Control:
    """
    Pantalla dedicada para agregar una o múltiples playlists por saltos de línea,
    filtrar sus pistas mediante casillas y enviarlas a la cola de descarga.
    """
    estado = {
        "modo_global": modo_inicial if modo_inicial in ("MP4", "MP3", "FLAC") else "MP4",
        "analizando": False,
        "urls_analizadas": set(),
        "tarjetas": [],  # lista de dicts de estado por playlist
    }

    campo_enlaces = ft.TextField(
        multiline=True,
        min_lines=3,
        max_lines=5,
        hint_text="Pega uno o varios enlaces de playlists (uno por línea)...",
        text_size=13,
        bgcolor="#101017",
        border_color="#2e2e42",
        border_radius=10,
    )

    texto_estado = ft.Text(
        "Pega los enlaces arriba y pulsa Analizar para elegir pistas, o envíalos directo a la cola.",
        size=12,
        color="#a8dadc",
    )

    columna_tarjetas = ft.Column(spacing=10)
    texto_vacio = ft.Container(
        padding=20,
        alignment=ft.alignment.center,
        content=ft.Text(
            "Las playlists analizadas aparecerán aquí con su lista interna.",
            size=12,
            color="#5e5e74",
            text_align=ft.TextAlign.CENTER,
        ),
    )
    columna_tarjetas.controls.append(texto_vacio)

    # Selector de formato y calidad global
    opciones_iniciales = _opciones_calidad_para(estado["modo_global"])
    menu_calidad_global = ft.Dropdown(
        label="Calidad general",
        bgcolor="#101017",
        border_color="#2e2e42",
        border_radius=10,
        options=[ft.dropdown.Option(key=op, text=op) for op in opciones_iniciales],
        value=opciones_iniciales[0],
    )

    def cambiar_modo_global(nuevo_modo: str):
        estado["modo_global"] = nuevo_modo
        btn_g_mp4.bgcolor = "#3a86ff" if nuevo_modo == "MP4" else "#20202e"
        btn_g_mp3.bgcolor = "#3a86ff" if nuevo_modo == "MP3" else "#20202e"
        btn_g_flac.bgcolor = "#8338ec" if nuevo_modo == "FLAC" else "#20202e"

        opciones = _opciones_calidad_para(nuevo_modo)
        menu_calidad_global.value = None
        menu_calidad_global.options = [ft.dropdown.Option(key=op, text=op) for op in opciones]
        menu_calidad_global.value = opciones[0]
        pagina.update()

    btn_g_mp4 = ft.ElevatedButton(
        "MP4",
        bgcolor="#3a86ff" if estado["modo_global"] == "MP4" else "#20202e",
        color="#ffffff",
        expand=True,
        on_click=lambda _: cambiar_modo_global("MP4"),
    )
    btn_g_mp3 = ft.ElevatedButton(
        "MP3",
        bgcolor="#3a86ff" if estado["modo_global"] == "MP3" else "#20202e",
        color="#ffffff",
        expand=True,
        on_click=lambda _: cambiar_modo_global("MP3"),
    )
    btn_g_flac = ft.ElevatedButton(
        "FLAC",
        bgcolor="#8338ec" if estado["modo_global"] == "FLAC" else "#20202e",
        color="#ffffff",
        expand=True,
        on_click=lambda _: cambiar_modo_global("FLAC"),
    )

    async def pegar_enlaces(e):
        texto = await pagina.get_clipboard_async()
        if texto:
            actual = (campo_enlaces.value or "").strip()
            campo_enlaces.value = f"{actual}\n{texto.strip()}" if actual else texto.strip()
            pagina.update()

    def crear_tarjeta_playlist(datos: dict):
        if texto_vacio in columna_tarjetas.controls:
            columna_tarjetas.controls.remove(texto_vacio)

        entradas = datos.get("entradas", [])
        digitos = 3 if len(entradas) >= 100 else 2
        checks_items = []

        txt_contador = ft.Text(
            f"{len(entradas)} de {len(entradas)} seleccionados • {datos['autor']}",
            size=11,
            color="#8a8a9e",
        )

        def actualizar_contador():
            marcados = sum(1 for c, _ in checks_items if c.value)
            txt_contador.value = f"{marcados} de {len(checks_items)} seleccionados • {datos['autor']}"

        def on_check_maestro(e):
            nuevo_val = bool(check_maestro.value)
            for chk, _ in checks_items:
                chk.value = nuevo_val
            actualizar_contador()
            pagina.update()

        def on_check_item(e):
            check_maestro.value = all(bool(c.value) for c, _ in checks_items)
            actualizar_contador()
            pagina.update()

        check_maestro = ft.Checkbox(value=True, active_color="#3a86ff", on_change=on_check_maestro)

        col_sublista = ft.Column(spacing=2)
        for item in entradas:
            etiqueta_item = f"{item['indice']:0{digitos}d} - {item['titulo']}"
            if len(etiqueta_item) > 48:
                etiqueta_item = etiqueta_item[:45] + "..."
            chk = ft.Checkbox(
                label=etiqueta_item,
                value=True,
                active_color="#2a9d8f",
                on_change=on_check_item,
            )
            checks_items.append((chk, item))
            col_sublista.controls.append(chk)

        contenedor_sublista = ft.Container(
            bgcolor="#101017",
            border_radius=8,
            padding=ft.padding.symmetric(horizontal=8, vertical=6),
            content=col_sublista,
            visible=True,
        )

        # Configuración individual opcional
        modo_local = estado["modo_global"]
        ops_local = _opciones_calidad_para(modo_local)

        dd_formato_local = ft.Dropdown(
            label="Formato",
            width=120,
            bgcolor="#101017",
            border_color="#2e2e42",
            border_radius=8,
            options=[
                ft.dropdown.Option(key="MP4", text="Video MP4"),
                ft.dropdown.Option(key="MP3", text="Audio MP3"),
                ft.dropdown.Option(key="FLAC", text="Audio FLAC"),
            ],
            value=modo_local,
        )

        dd_calidad_local = ft.Dropdown(
            label="Calidad",
            expand=True,
            bgcolor="#101017",
            border_color="#2e2e42",
            border_radius=8,
            options=[ft.dropdown.Option(key=op, text=op) for op in ops_local],
            value=ops_local[0],
        )

        def on_cambio_formato_local(e):
            ops = _opciones_calidad_para(dd_formato_local.value or "MP4")
            dd_calidad_local.value = None
            dd_calidad_local.options = [ft.dropdown.Option(key=op, text=op) for op in ops]
            dd_calidad_local.value = ops[0]
            pagina.update()

        dd_formato_local.on_change = on_cambio_formato_local

        fila_config_local = ft.Row(
            controls=[dd_formato_local, dd_calidad_local],
            spacing=8,
            visible=False,
        )

        def on_usar_global(e):
            fila_config_local.visible = not bool(chk_usar_global.value)
            pagina.update()

        chk_usar_global = ft.Checkbox(
            label="Usar configuración general",
            value=True,
            active_color="#2a9d8f",
            on_change=on_usar_global,
        )

        def alternar_sublista(e):
            contenedor_sublista.visible = not contenedor_sublista.visible
            btn_plegar.text = "Ocultar" if contenedor_sublista.visible else "Mostrar"
            pagina.update()

        btn_plegar = ft.TextButton("Ocultar", on_click=alternar_sublista)

        registro = {
            "datos": datos,
            "checks_items": checks_items,
            "chk_usar_global": chk_usar_global,
            "dd_formato_local": dd_formato_local,
            "dd_calidad_local": dd_calidad_local,
            "contenedor": None,
        }

        def quitar_tarjeta(e):
            if registro in estado["tarjetas"]:
                estado["tarjetas"].remove(registro)
                estado["urls_analizadas"].discard(datos.get("url_trabajo", ""))
            if registro["contenedor"] in columna_tarjetas.controls:
                columna_tarjetas.controls.remove(registro["contenedor"])
            if not estado["tarjetas"]:
                columna_tarjetas.controls.append(texto_vacio)
            pagina.update()

        tarjeta = ft.Container(
            bgcolor="#181822",
            border=ft.border.all(1, "#2a2a3c"),
            border_radius=12,
            padding=12,
            content=ft.Column(
                spacing=6,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            check_maestro,
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text(
                                        datos["titulo"],
                                        size=14,
                                        weight=ft.FontWeight.BOLD,
                                        color="#ffffff",
                                        max_lines=2,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    txt_contador,
                                ],
                            ),
                        ],
                    ),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        spacing=4,
                        controls=[
                            btn_plegar,
                            ft.TextButton(
                                "Quitar",
                                style=ft.ButtonStyle(color="#e63946"),
                                on_click=quitar_tarjeta,
                            ),
                        ],
                    ),
                    chk_usar_global,
                    fila_config_local,
                    contenedor_sublista,
                ],
            ),
        )
        registro["contenedor"] = tarjeta
        estado["tarjetas"].append(registro)
        columna_tarjetas.controls.append(tarjeta)
        pagina.update()

    def iniciar_analisis(e):
        if estado["analizando"]:
            return
        enlaces = _extraer_enlaces_unicos(campo_enlaces.value)
        pendientes = [u for u in enlaces if u not in estado["urls_analizadas"]]
        if not pendientes:
            texto_estado.value = "No hay enlaces nuevos válidos para analizar."
            texto_estado.color = "#e63946"
            pagina.update()
            return

        estado["analizando"] = True
        btn_analizar.disabled = True
        btn_analizar.text = "Analizando..."
        texto_estado.value = f"Leyendo {len(pendientes)} playlist(s)..."
        texto_estado.color = "#a8dadc"
        pagina.update()

        def tarea():
            errores = 0
            for idx, url in enumerate(pendientes, start=1):
                texto_estado.value = f"Analizando playlist {idx} de {len(pendientes)}..."
                pagina.update()
                try:
                    datos = motor.obtener_informacion_video(url, modo_playlist=True)
                    if not datos.get("es_playlist"):
                        errores += 1
                        continue
                    estado["urls_analizadas"].add(url)
                    estado["urls_analizadas"].add(datos.get("url_trabajo", url))
                    crear_tarjeta_playlist(datos)
                except Exception:
                    errores += 1

            estado["analizando"] = False
            btn_analizar.disabled = False
            btn_analizar.text = "Analizar Playlists"
            campo_enlaces.value = ""
            if errores == 0:
                texto_estado.value = "Playlists cargadas. Marca lo que deseas y envía a la cola."
                texto_estado.color = "#2a9d8f"
            else:
                texto_estado.value = f"Listo ({errores} enlace(s) no eran listas válidas o estaban privados)."
                texto_estado.color = "#e9c46a"
            pagina.update()

        threading.Thread(target=tarea, daemon=True).start()

    def enviar_cola(e):
        modo_g = estado["modo_global"]
        etiq_g = menu_calidad_global.value or _opciones_calidad_para(modo_g)[0]
        val_g = _valor_calidad_para(modo_g, etiq_g)

        tareas = []
        for reg in estado["tarjetas"]:
            urls_sel = [it["url"] for chk, it in reg["checks_items"] if chk.value]
            if not urls_sel:
                continue
            if reg["chk_usar_global"].value:
                m_final, e_final = modo_g, etiq_g
            else:
                m_final = reg["dd_formato_local"].value or modo_g
                e_final = reg["dd_calidad_local"].value or _opciones_calidad_para(m_final)[0]

            tareas.append({
                "tipo": "playlist",
                "url": reg["datos"]["url_trabajo"],
                "titulo": reg["datos"]["titulo"],
                "urls": urls_sel,
                "modo_formato": m_final,
                "calidad": _valor_calidad_para(m_final, e_final),
                "etiqueta_calidad": e_final,
            })

        # Enlaces escritos sin pre-analizar (análisis diferido automático al llegar su turno)
        for url in _extraer_enlaces_unicos(campo_enlaces.value):
            if url not in estado["urls_analizadas"]:
                tareas.append({
                    "tipo": "playlist",
                    "url": url,
                    "titulo": "Playlist pendiente de análisis",
                    "urls": None,
                    "modo_formato": modo_g,
                    "calidad": val_g,
                    "etiqueta_calidad": etiq_g,
                })

        if not tareas:
            texto_estado.value = "Agrega al menos una playlist con elementos seleccionados."
            texto_estado.color = "#e63946"
            pagina.update()
            return

        on_encolar(tareas)
        on_volver()

    btn_analizar = ft.ElevatedButton(
        text="Analizar Playlists",
        bgcolor="#e63946",
        color="#ffffff",
        height=42,
        expand=True,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
        on_click=iniciar_analisis,
    )

    return ft.Column(
        spacing=12,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.START,
                spacing=6,
                controls=[
                    ft.IconButton(
                        icon=ft.icons.ARROW_BACK,
                        icon_color="#ffffff",
                        on_click=lambda _: on_volver(),
                    ),
                    ft.Column(
                        spacing=1,
                        controls=[
                            ft.Text("Playlists en cola", size=20, weight=ft.FontWeight.BOLD, color="#ffffff"),
                            ft.Text("Carpetas numeradas en Download/YTPY", size=11, color="#8a8a9e"),
                        ],
                    ),
                ],
            ),
            ft.Container(
                bgcolor="#181822",
                border=ft.border.all(1, "#262636"),
                border_radius=14,
                padding=14,
                content=ft.Column(
                    spacing=10,
                    controls=[
                        campo_enlaces,
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.ElevatedButton(
                                    "Pegar",
                                    bgcolor="#262638",
                                    color="#ffffff",
                                    height=42,
                                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
                                    on_click=pegar_enlaces,
                                ),
                                btn_analizar,
                            ],
                        ),
                        texto_estado,
                    ],
                ),
            ),
            columna_tarjetas,
            ft.Container(
                bgcolor="#181822",
                border=ft.border.all(1, "#262636"),
                border_radius=14,
                padding=14,
                content=ft.Column(
                    spacing=10,
                    controls=[
                        ft.Text("Configuración general", size=13, weight=ft.FontWeight.BOLD, color="#ffffff"),
                        ft.Row(controls=[btn_g_mp4, btn_g_mp3, btn_g_flac], spacing=8),
                        menu_calidad_global,
                        ft.ElevatedButton(
                            text="Enviar Playlists a la Cola",
                            bgcolor="#2a9d8f",
                            color="#ffffff",
                            height=46,
                            width=400,
                            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
                            on_click=enviar_cola,
                        ),
                    ],
                ),
            ),
        ],
    )


def construir_vista_cola_videos(
    pagina: ft.Page, motor, modo_inicial: str, on_volver, on_encolar
) -> ft.Control:
    """
    Pantalla dedicada para agregar múltiples videos individuales por saltos de línea.
    Se descargan en cola dentro de Download/YTPY/Video o Download/YTPY/Audio.
    """
    estado = {
        "modo": modo_inicial if modo_inicial in ("MP4", "MP3", "FLAC") else "MP4",
        "cargando": False,
        "urls_cargadas": set(),
        "items": [],  # lista de (Checkbox, dict_info)
    }

    campo_enlaces = ft.TextField(
        multiline=True,
        min_lines=3,
        max_lines=5,
        hint_text="Pega varios enlaces de YouTube (uno por línea)...",
        text_size=13,
        bgcolor="#101017",
        border_color="#2e2e42",
        border_radius=10,
    )

    texto_estado = ft.Text(
        "Pega los enlaces y pulsa Cargar Lista, o envíalos directo a la cola.",
        size=12,
        color="#a8dadc",
    )

    columna_items = ft.Column(spacing=4)
    texto_vacio = ft.Container(
        padding=20,
        alignment=ft.alignment.center,
        content=ft.Text(
            "Los videos cargados aparecerán aquí para seleccionarlos.",
            size=12,
            color="#5e5e74",
            text_align=ft.TextAlign.CENTER,
        ),
    )
    columna_items.controls.append(texto_vacio)

    def actualizar_contador():
        marcados = sum(1 for c, _ in estado["items"] if c.value)
        total = len(estado["items"])
        texto_estado.value = f"{marcados} de {total} videos seleccionados."
        texto_estado.color = "#2a9d8f"

    def on_todos(e):
        val = bool(check_todos.value)
        for chk, _ in estado["items"]:
            chk.value = val
        actualizar_contador()
        pagina.update()

    def on_item(e):
        check_todos.value = all(bool(c.value) for c, _ in estado["items"])
        actualizar_contador()
        pagina.update()

    check_todos = ft.Checkbox(
        label="Seleccionar / deseleccionar todos",
        value=True,
        active_color="#3a86ff",
        on_change=on_todos,
    )

    opciones_ini = _opciones_calidad_para(estado["modo"])
    menu_calidad = ft.Dropdown(
        label="Calidad",
        bgcolor="#101017",
        border_color="#2e2e42",
        border_radius=10,
        options=[ft.dropdown.Option(key=op, text=op) for op in opciones_ini],
        value=opciones_ini[0],
    )

    def cambiar_modo(nuevo_modo: str):
        estado["modo"] = nuevo_modo
        btn_mp4.bgcolor = "#3a86ff" if nuevo_modo == "MP4" else "#20202e"
        btn_mp3.bgcolor = "#3a86ff" if nuevo_modo == "MP3" else "#20202e"
        btn_flac.bgcolor = "#8338ec" if nuevo_modo == "FLAC" else "#20202e"

        ops = _opciones_calidad_para(nuevo_modo)
        menu_calidad.value = None
        menu_calidad.options = [ft.dropdown.Option(key=op, text=op) for op in ops]
        menu_calidad.value = ops[0]
        pagina.update()

    btn_mp4 = ft.ElevatedButton(
        "MP4",
        bgcolor="#3a86ff" if estado["modo"] == "MP4" else "#20202e",
        color="#ffffff",
        expand=True,
        on_click=lambda _: cambiar_modo("MP4"),
    )
    btn_mp3 = ft.ElevatedButton(
        "MP3",
        bgcolor="#3a86ff" if estado["modo"] == "MP3" else "#20202e",
        color="#ffffff",
        expand=True,
        on_click=lambda _: cambiar_modo("MP3"),
    )
    btn_flac = ft.ElevatedButton(
        "FLAC",
        bgcolor="#8338ec" if estado["modo"] == "FLAC" else "#20202e",
        color="#ffffff",
        expand=True,
        on_click=lambda _: cambiar_modo("FLAC"),
    )

    async def pegar_enlaces(e):
        texto = await pagina.get_clipboard_async()
        if texto:
            actual = (campo_enlaces.value or "").strip()
            campo_enlaces.value = f"{actual}\n{texto.strip()}" if actual else texto.strip()
            pagina.update()

    def cargar_titulos(e):
        if estado["cargando"]:
            return
        enlaces = _extraer_enlaces_unicos(campo_enlaces.value)
        pendientes = [u for u in enlaces if u not in estado["urls_cargadas"]]
        if not pendientes:
            texto_estado.value = "No hay enlaces nuevos válidos."
            texto_estado.color = "#e63946"
            pagina.update()
            return

        estado["cargando"] = True
        btn_cargar.disabled = True
        btn_cargar.text = "Cargando..."
        texto_estado.value = f"Obteniendo títulos (0/{len(pendientes)})..."
        texto_estado.color = "#a8dadc"
        pagina.update()

        def tarea():
            for idx, url in enumerate(pendientes, start=1):
                info = motor.obtener_titulo_rapido_video(url)
                estado["urls_cargadas"].add(url)
                if texto_vacio in columna_items.controls:
                    columna_items.controls.remove(texto_vacio)

                num = len(estado["items"]) + 1
                titulo_corto = info["titulo"]
                if len(titulo_corto) > 48:
                    titulo_corto = titulo_corto[:45] + "..."

                chk = ft.Checkbox(
                    label=f"{num:02d}. {titulo_corto}",
                    value=True,
                    active_color="#2a9d8f",
                    on_change=on_item,
                )
                estado["items"].append((chk, info))
                columna_items.controls.append(
                    ft.Container(
                        bgcolor="#181822",
                        border=ft.border.all(1, "#262636"),
                        border_radius=8,
                        padding=ft.padding.symmetric(horizontal=8, vertical=4),
                        content=chk,
                    )
                )
                texto_estado.value = f"Obteniendo títulos ({idx}/{len(pendientes)})..."
                pagina.update()

            estado["cargando"] = False
            btn_cargar.disabled = False
            btn_cargar.text = "Cargar Lista"
            campo_enlaces.value = ""
            actualizar_contador()
            pagina.update()

        threading.Thread(target=tarea, daemon=True).start()

    def enviar_cola(e):
        modo = estado["modo"]
        etiq = menu_calidad.value or _opciones_calidad_para(modo)[0]
        val = _valor_calidad_para(modo, etiq)

        tareas = []
        for chk, info in estado["items"]:
            if chk.value:
                tareas.append({
                    "tipo": "video",
                    "url": info["url"],
                    "titulo": info["titulo"],
                    "modo_formato": modo,
                    "calidad": val,
                    "etiqueta_calidad": etiq,
                    "calidad_flexible": True,
                })

        for url in _extraer_enlaces_unicos(campo_enlaces.value):
            if url not in estado["urls_cargadas"]:
                tareas.append({
                    "tipo": "video",
                    "url": url,
                    "titulo": url,
                    "modo_formato": modo,
                    "calidad": val,
                    "etiqueta_calidad": etiq,
                    "calidad_flexible": True,
                })

        if not tareas:
            texto_estado.value = "Agrega o marca al menos un video."
            texto_estado.color = "#e63946"
            pagina.update()
            return

        on_encolar(tareas)
        on_volver()

    btn_cargar = ft.ElevatedButton(
        text="Cargar Lista",
        bgcolor="#3a86ff",
        color="#ffffff",
        height=42,
        expand=True,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
        on_click=cargar_titulos,
    )

    return ft.Column(
        spacing=12,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.START,
                spacing=6,
                controls=[
                    ft.IconButton(
                        icon=ft.icons.ARROW_BACK,
                        icon_color="#ffffff",
                        on_click=lambda _: on_volver(),
                    ),
                    ft.Column(
                        spacing=1,
                        controls=[
                            ft.Text("Videos en cola", size=20, weight=ft.FontWeight.BOLD, color="#ffffff"),
                            ft.Text("Se guardan en Video/ o Audio/", size=11, color="#8a8a9e"),
                        ],
                    ),
                ],
            ),
            ft.Container(
                bgcolor="#181822",
                border=ft.border.all(1, "#262636"),
                border_radius=14,
                padding=14,
                content=ft.Column(
                    spacing=10,
                    controls=[
                        campo_enlaces,
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.ElevatedButton(
                                    "Pegar",
                                    bgcolor="#262638",
                                    color="#ffffff",
                                    height=42,
                                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
                                    on_click=pegar_enlaces,
                                ),
                                btn_cargar,
                            ],
                        ),
                        check_todos,
                        texto_estado,
                    ],
                ),
            ),
            columna_items,
            ft.Container(
                bgcolor="#181822",
                border=ft.border.all(1, "#262636"),
                border_radius=14,
                padding=14,
                content=ft.Column(
                    spacing=10,
                    controls=[
                        ft.Text("Formato y calidad", size=13, weight=ft.FontWeight.BOLD, color="#ffffff"),
                        ft.Row(controls=[btn_mp4, btn_mp3, btn_flac], spacing=8),
                        menu_calidad,
                        ft.ElevatedButton(
                            text="Enviar Videos a la Cola",
                            bgcolor="#2a9d8f",
                            color="#ffffff",
                            height=46,
                            width=400,
                            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
                            on_click=enviar_cola,
                        ),
                    ],
                ),
            ),
        ],
    )
