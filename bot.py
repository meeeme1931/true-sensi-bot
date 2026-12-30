import datetime
import io
import os
import threading

import discord
from discord import app_commands
from flask import Flask

# ==============================================================================
# 1. SERVIDOR WEB CON FLASK (PARA RENDER + UPTIMEROBOT)
# ==============================================================================
app = Flask(__name__)


@app.route("/")
def home():
  return "TRUE SENSI bot activo", 200


def run_web():
  port = int(os.environ.get("PORT", 10000))
  app.run(host="0.0.0.0", port=port)


# ==============================================================================
# 2. CONFIGURACIÓN DE TRUE SENSI (REEMPLAZA CON TUS IDs REALES)
# ==============================================================================
# IDs de canales (int)
CANAL_BIENVENIDA_ID = 1587691336767774731  # #⚡・bienvenida-inicio
CANAL_REGLAS_ID = 1587691396922613810  # #📋・reglas
CANAL_CATALOGO_ID = 1587691547800113233  # #🛒・catálogo-completo
CANAL_ENVIOS_ID = 1587691629358354593  # #📦・envíos-y-estado
CANAL_LOGS_TICKETS_ID = 1587692149506441277  # #📜・logs-tickets
CATEGORIA_TICKETS_ID = 1587691668151472199  # Categoría donde se crearán los canales de tickets

# IDs de roles (int)
ROL_MIEMBRO_ID = 1587698819108442313  # Comunidad / Miembro
ROL_CLIENTE_VERIFICADO_ID = 1587698655849095283  # Cliente Verificado
ROL_STAFF_SOPORTE_ID = 1587698579768741978  # Staff / Soporte

# Opcional: pon el ID de tu servidor para que los comandos /slash aparezcan al instante
GUILD_ID = 1580101964916723805


# ==============================================================================
# 3. CLIENTE DE DISCORD
# ==============================================================================
intents = discord.Intents.default()
intents.members = True
intents.message_content = True


class TrueSensiBot(discord.Client):

  def __init__(self):
    super().__init__(intents=intents)
    self.tree = app_commands.CommandTree(self)

  async def setup_hook(self):
    # Registra vistas persistentes para que los botones de tickets sigan funcionando tras reiniciar
    self.add_view(TicketPanelView())
    if GUILD_ID:
      guild = discord.Object(id=GUILD_ID)
      self.tree.copy_global_to(guild=guild)
      await self.tree.sync(guild=guild)
    else:
      await self.tree.sync()


bot = TrueSensiBot()


def es_staff(member: discord.Member) -> bool:
  if member.guild_permissions.administrator:
    return True
  if ROL_STAFF_SOPORTE_ID and any(
      r.id == ROL_STAFF_SOPORTE_ID for r in member.roles
  ):
    return True
  return False


# ==============================================================================
# 4. SISTEMA DE TICKETS
# ==============================================================================
MOTIVOS_TICKET = {
    "compra": ("Compra / Pedido", "pedido"),
    "soporte": ("Soporte técnico", "soporte"),
    "garantia": ("Garantía / Reembolso", "garantia"),
    "dudas": ("Dudas", "duda"),
}


async def crear_canal_ticket(interaction: discord.Interaction, motivo_key: str):
  await interaction.response.defer(ephemeral=True)
  guild = interaction.guild
  user = interaction.user

  if not isinstance(user, discord.Member) or guild is None:
    await interaction.followup.send(
        "Solo puedes abrir tickets dentro del servidor.", ephemeral=True
    )
    return

  etiqueta_motivo, prefijo = MOTIVOS_TICKET[motivo_key]

  # Evita múltiples tickets abiertos del mismo usuario con el mismo prefijo
  nombre_limpio = "".join(
      c for c in user.name.lower() if c.isalnum() or c in ("-", "_")
  )[:15]
  nombre_canal = f"ticket-{prefijo}-{nombre_limpio}"

  existente = discord.utils.get(guild.text_channels, name=nombre_canal)
  if existente:
    await interaction.followup.send(
        f"Ya tienes un ticket abierto en {existente.mention}.", ephemeral=True
    )
    return

  categoria = (
      guild.get_channel(CATEGORIA_TICKETS_ID)
      if CATEGORIA_TICKETS_ID
      else None
  )
  if categoria and not isinstance(categoria, discord.CategoryChannel):
    categoria = None

  rol_staff = (
      guild.get_role(ROL_STAFF_SOPORTE_ID) if ROL_STAFF_SOPORTE_ID else None
  )

  overwrites = {
      guild.default_role: discord.PermissionOverwrite(view_channel=False),
      user: discord.PermissionOverwrite(
          view_channel=True,
          send_messages=True,
          attach_files=True,
          embed_links=True,
          read_message_history=True,
      ),
      guild.me: discord.PermissionOverwrite(
          view_channel=True,
          send_messages=True,
          manage_channels=True,
          manage_messages=True,
          read_message_history=True,
      ),
  }

  if rol_staff:
    overwrites[rol_staff] = discord.PermissionOverwrite(
        view_channel=True,
        send_messages=True,
        attach_files=True,
        embed_links=True,
        manage_messages=True,
        read_message_history=True,
    )

  try:
    canal_ticket = await guild.create_text_channel(
        name=nombre_canal,
        category=categoria,
        overwrites=overwrites,
        reason=f"Ticket de {user} ({etiqueta_motivo})",
    )
  except discord.Forbidden:
    await interaction.followup.send(
        "No tengo permisos para crear canales. Revisa mi rol y permisos en"
        " TRUE SENSI.",
        ephemeral=True,
    )
    return

  embed = discord.Embed(
      title=f"Ticket abierto · {etiqueta_motivo}",
      description=(
          f"Hola {user.mention}, gracias por contactar a **TRUE SENSI**.\n"
          "Cuéntanos tu caso con claridad y sin rodeos; nuestro equipo te"
          " atenderá lo antes posible."
      ),
      color=discord.Color.blurple(),
  )
  embed.add_field(name="Motivo", value=etiqueta_motivo, inline=True)
  embed.add_field(
      name="Usuario", value=f"{user} (`{user.id}`)", inline=True
  )
  embed.set_footer(
      text="Para cerrar este ticket cuando termine, usa /cerrar-ticket"
  )

  mencion_staff = rol_staff.mention if rol_staff else ""
  await canal_ticket.send(
      content=f"{user.mention} {mencion_staff}".strip(), embed=embed
  )
  await interaction.followup.send(
      f"Tu ticket está listo en {canal_ticket.mention}.", ephemeral=True
  )


class TicketPanelView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Compra / Pedido",
      style=discord.ButtonStyle.success,
      emoji="🛒",
      custom_id="ts_ticket_compra",
  )
  async def btn_compra(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await crear_canal_ticket(interaction, "compra")

  @discord.ui.button(
      label="Soporte técnico",
      style=discord.ButtonStyle.primary,
      emoji="🛠️",
      custom_id="ts_ticket_soporte",
  )
  async def btn_soporte(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await crear_canal_ticket(interaction, "soporte")

  @discord.ui.button(
      label="Garantía / Reembolso",
      style=discord.ButtonStyle.secondary,
      emoji="🛡️",
      custom_id="ts_ticket_garantia",
  )
  async def btn_garantia(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await crear_canal_ticket(interaction, "garantia")

  @discord.ui.button(
      label="Dudas",
      style=discord.ButtonStyle.secondary,
      emoji="❓",
      custom_id="ts_ticket_dudas",
  )
  async def btn_dudas(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await crear_canal_ticket(interaction, "dudas")


# ==============================================================================
# 5. EVENTOS (LISTO Y BIENVENIDA)
# ==============================================================================
@bot.event
async def on_ready():
  print(f"Conectado como {bot.user} (ID: {bot.user.id})")


@bot.event
async def on_member_join(member: discord.Member):
  guild = member.guild

  # Asignar rol base Comunidad / Miembro
  if ROL_MIEMBRO_ID:
    rol_miembro = guild.get_role(ROL_MIEMBRO_ID)
    if rol_miembro:
      try:
        await member.add_roles(
            rol_miembro, reason="Rol base al entrar a TRUE SENSI"
        )
      except discord.Forbidden:
        pass

  if not CANAL_BIENVENIDA_ID:
    return

  canal = guild.get_channel(CANAL_BIENVENIDA_ID)
  if not isinstance(canal, discord.TextChannel):
    return

  txt_reglas = f"<#{CANAL_REGLAS_ID}>" if CANAL_REGLAS_ID else "las reglas"
  txt_catalogo = (
      f"<#{CANAL_CATALOGO_ID}>" if CANAL_CATALOGO_ID else "el catálogo"
  )

  embed = discord.Embed(
      title="Bienvenido a TRUE SENSI",
      description=(
          f"Hola {member.mention}, qué bueno tenerte por aquí.\n"
          "Comunidad activa, información clara y tratos directos sin letra"
          " pequeña."
      ),
      color=discord.Color.purple(),
  )
  embed.add_field(
      name="Primeros pasos",
      value=(
          f"• Revisa {txt_reglas} y nuestras políticas.\n"
          f"• Explora {txt_catalogo} con precios y disponibilidad reales.\n"
          "• Si necesitas comprar o pedir ayuda, abre un ticket en soporte."
      ),
      inline=False,
  )
  embed.set_thumbnail(
      url=member.display_avatar.url if member.display_avatar else None
  )
  await canal.send(embed=embed)


# ==============================================================================
# 6. COMANDOS SLASH (/panel-tickets, /cerrar-ticket, /verificar-cliente, /estado-envios)
# ==============================================================================
@bot.tree.command(
    name="panel-tickets",
    description="Publica el panel de botones para abrir tickets en TRUE SENSI",
)
async def panel_tickets(interaction: discord.Interaction):
  if not isinstance(interaction.user, discord.Member) or not es_staff(
      interaction.user
  ):
    await interaction.response.send_message(
        "No tienes permisos para usar este comando.", ephemeral=True
    )
    return

  embed = discord.Embed(
      title="Atención y Tickets · TRUE SENSI",
      description=(
          "Selecciona el motivo de tu consulta para abrir un canal privado con"
          " nuestro equipo.\n"
          "Por seguridad, no compartas datos sensibles en canales públicos."
      ),
      color=discord.Color.blurple(),
  )
  await interaction.channel.send(embed=embed, view=TicketPanelView())
  await interaction.response.send_message(
      "Panel de tickets publicado.", ephemeral=True
  )


@bot.tree.command(
    name="cerrar-ticket",
    description="Guarda un resumen del ticket en logs y cierra el canal actual",
)
@app_commands.describe(motivo="Motivo breve del cierre")
async def cerrar_ticket(
    interaction: discord.Interaction, motivo: str = "Resuelto"
):
  canal = interaction.channel
  if not isinstance(canal, discord.TextChannel) or not canal.name.startswith(
      "ticket-"
  ):
    await interaction.response.send_message(
        "Este comando solo se puede usar dentro de un canal de ticket.",
        ephemeral=True,
    )
    return

  if not isinstance(interaction.user, discord.Member):
    return

  await interaction.response.send_message(
      "Guardando registro y cerrando ticket en 3 segundos..."
  )

  # Genera transcripción simple de los últimos mensajes
  lineas = []
  async for msg in canal.history(limit=200, oldest_first=True):
    hora = msg.created_at.strftime("%Y-%m-%d %H:%M")
    contenido = msg.content or "[adjunto/embed]"
    lineas.append(f"[{hora}] {msg.author}: {contenido}")

  transcripcion_texto = "\n".join(lineas) if lineas else "(Sin mensajes)"
  archivo_log = discord.File(
      io.BytesIO(transcripcion_texto.encode("utf-8")),
      filename=f"{canal.name}.txt",
  )

  if CANAL_LOGS_TICKETS_ID and interaction.guild:
    canal_logs = interaction.guild.get_channel(CANAL_LOGS_TICKETS_ID)
    if isinstance(canal_logs, discord.TextChannel):
      ahora = datetime.datetime.now(datetime.timezone.utc).strftime(
          "%Y-%m-%d %H:%M UTC"
      )
      embed_log = discord.Embed(
          title="Ticket cerrado",
          color=discord.Color.orange(),
      )
      embed_log.add_field(name="Canal", value=f"`{canal.name}`", inline=True)
      embed_log.add_field(
          name="Cerrado por", value=interaction.user.mention, inline=True
      )
      embed_log.add_field(name="Motivo", value=motivo, inline=False)
      embed_log.set_footer(text=ahora)
      await canal_logs.send(embed=embed_log, file=archivo_log)

  await canal.delete(reason=f"Ticket cerrado por {interaction.user}: {motivo}")


@bot.tree.command(
    name="verificar-cliente",
    description="Asigna el rol Cliente Verificado a un comprador",
)
@app_commands.describe(usuario="Miembro que completó una compra")
async def verificar_cliente(
    interaction: discord.Interaction, usuario: discord.Member
):
  if not isinstance(interaction.user, discord.Member) or not es_staff(
      interaction.user
  ):
    await interaction.response.send_message(
        "No tienes permisos para usar este comando.", ephemeral=True
    )
    return

  if not ROL_CLIENTE_VERIFICADO_ID or not interaction.guild:
    await interaction.response.send_message(
        "Falta configurar ROL_CLIENTE_VERIFICADO_ID en bot.py.", ephemeral=True
    )
    return

  rol = interaction.guild.get_role(ROL_CLIENTE_VERIFICADO_ID)
  if not rol:
    await interaction.response.send_message(
        "No encontré el rol de Cliente Verificado.", ephemeral=True
    )
    return

  try:
    await usuario.add_roles(
        rol, reason=f"Verificado por {interaction.user} en TRUE SENSI"
    )
    await interaction.response.send_message(
        f"Se asignó **{rol.name}** a {usuario.mention}.", ephemeral=True
    )
  except discord.Forbidden:
    await interaction.response.send_message(
        "No tengo permisos para asignar ese rol. Revisa que mi rol esté por"
        " encima.",
        ephemeral=True,
    )


@bot.tree.command(
    name="estado-envios",
    description="Publica una actualización transparente en el canal de envíos",
)
@app_commands.describe(
    mensaje="Estado real de entregas, tiempos o novedades"
)
async def estado_envios(interaction: discord.Interaction, mensaje: str):
  if not isinstance(interaction.user, discord.Member) or not es_staff(
      interaction.user
  ):
    await interaction.response.send_message(
        "No tienes permisos para usar este comando.", ephemeral=True
    )
    return

  if not CANAL_ENVIOS_ID or not interaction.guild:
    await interaction.response.send_message(
        "Falta configurar CANAL_ENVIOS_ID en bot.py.", ephemeral=True
    )
    return

  canal = interaction.guild.get_channel(CANAL_ENVIOS_ID)
  if not isinstance(canal, discord.TextChannel):
    await interaction.response.send_message(
        "El canal de envíos configurado no es válido.", ephemeral=True
    )
    return

  embed = discord.Embed(
      title="Actualización de entregas y estado",
      description=mensaje,
      color=discord.Color.teal(),
  )
  embed.set_footer(text=f"Publicado por {interaction.user.display_name}")
  await canal.send(embed=embed)
  await interaction.response.send_message(
      f"Actualización enviada a {canal.mention}.", ephemeral=True
  )


# ==============================================================================
# 7. ARRANQUE (FLASK + BOT)
# ==============================================================================
if __name__ == "__main__":
  token = os.environ.get("DISCORD_TOKEN")
  if not token:
    raise RuntimeError(
        "Falta la variable de entorno DISCORD_TOKEN. Configúrala en Render."
    )

  threading.Thread(target=run_web, daemon=True).start()
  bot.run(token)
