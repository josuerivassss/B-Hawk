# Comandos visuales y cumpleaños

Abre [feature-preview.html](feature-preview.html) en un navegador para explorar las respuestas y simular una entrega. Las imágenes de ejemplo se generan con el mismo código que utiliza el bot. La interfaz de Discord se representa de forma aproximada.

## Comandos

| Comando | Resultado |
| --- | --- |
| `/welcome test` | Previsualiza la bienvenida para un miembro. Si se indica un canal, publica allí sin notificar menciones. Requiere Gestionar servidor. |
| `/avatar compare` | Compara dos avatares en PNG. Permite orientación horizontal o vertical y fondo oscuro o transparente. |
| `/image-palette` | Extrae de 2 a 8 colores de una imagen adjunta. En modo prefijo también acepta una imagen adjunta al mensaje respondido. |
| `/text-banner` | Genera un PNG con estilos hawk, minimal, outline, classic y gradient. Admite colores HEX y dimensiones. |

Las imágenes de entrada admiten hasta 8 MiB y 16 megapíxeles. Los banners admiten una línea de 1 a 80 caracteres.

## Configuración de cumpleaños

1. Al iniciar, B-Hawk aplica automáticamente las migraciones SQL pendientes de `migrations/` y registra cada archivo en `bhawk_schema_migrations`. La cuenta de PostgreSQL necesita permisos para crear tablas e índices. Conserva los archivos ya aplicados sin modificarlos.
2. Un administrador ejecuta `/birthdays channel` y `/birthdays timezone`, por ejemplo con `America/Mexico_City`. La zona predeterminada es UTC.
3. Opcionalmente, configura `/birthdays leap-day` para elegir el 28 de febrero o el 1 de marzo en años no bisiestos. El valor predeterminado es el 28 de febrero.
4. Configura el mensaje con `/birthdays message` y revisa el resultado con `/birthdays preview`. Se admiten los marcadores de Hawk, como `{user.mention}` y `{guild.name}`.
5. Activa el sistema con `/birthdays enable`. `/birthdays disable` detiene las celebraciones del servidor.
6. Opcionalmente configura `/birthday role` o `/birthdays role`. Sin argumento se elimina la configuración del rol. Hawk lo otorga durante 24 horas y retira los roles que asignó, incluso tras reiniciarse. Si el miembro ya tenía el rol, lo conserva. El rol debe estar por debajo del rol superior del bot.

Cada persona registra su fecha una sola vez con `/birthday set date:29/02` o con los campos de día y mes. El registro se comparte en todos los servidores participantes. `/birthday remove` lo elimina globalmente. `/birthday view`, `today` y `upcoming` permiten consultar fechas compartidas.

La configuración del servidor se guarda en MongoDB. Los registros globales, mensajes personalizados y el historial de entregas se guardan en PostgreSQL. El bot comprueba cada minuto la hora local del servidor y envía entre las 00:00 y las 03:00 inclusive. Si está apagado durante toda esa ventana, omite la celebración. No existe una hora configurable. Se registra una entrega por servidor, usuario y año para evitar duplicados entre procesos. Una interrupción después de reservar una entrega puede hacer que se omita ese saludo para evitar duplicarlo.

El bot necesita acceso al canal y permiso para enviar mensajes. La detección de miembros utiliza la caché de miembros de Discord y requiere el intent de miembros habilitado. Los mensajes personalizados con embeds requieren permiso para insertar enlaces.

## Regenerar la vista previa

Desde la raíz del repositorio ejecuta `python tools/generate_feature_preview.py`. El archivo HTML resultante funciona sin conexión.
