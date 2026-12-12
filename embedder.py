"""Embed builder (like Discohook).

/embed opens a form: title, description, colour, image URL and
thumbnail URL. In the builder you can go back and edit any embed,
set its footer (text + icon), add a link button, add more embeds
(up to 10 in
one message), response buttons and a select menu — each button/menu
replies with a message when someone clicks it or picks an option.
Replies are ephemeral (only the clicker sees them). A channel picker
chooses where the finished message goes (default: the channel where
you ran /embed).

build_embed() is the reusable bit — other modules can import it to
build embeds of their own.

Buttons and menus are saved in embedder.json so they keep working
after the bot restarts. Finished embeds are saved as templates in
saved_embeds.json — /embeds lists them, re-sends them (to a channel
you pick), loads them back into the builder to edit, or deletes them.

Each saved embed can have a custom variable name (set in /embeds).
Other modules can then refer to it as {{variable}} — the sticky
message uses this: a sticky whose text contains {{rules}} posts the
saved embed called "rules".
"""

import json
import os
import re
import time
import uuid

import discord

DATA_DIR = "/data" if os.path.isdir("/data") else "."
STORE_FILE = os.path.join(DATA_DIR, "embedder.json")
SAVED_FILE = os.path.join(DATA_DIR, "saved_embeds.json")

MAX_BUTTONS = 5
MAX_EMBEDS = 10
MAX_SAVED = 100
SAVED_PAGE_SIZE = 10


def load_store():
    try:
        with open(STORE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_store(store):
    with open(STORE_FILE, "w", encoding="utf-8") as f:
        json.dump(store, f)


def load_saved():
    """Saved embed templates: {id: {name, variable, inputs, link_button, components, channel_id, message_id, by, created_at}}."""
    try:
        with open(SAVED_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_saved(saved):
    with open(SAVED_FILE, "w", encoding="utf-8") as f:
        json.dump(saved, f)


VARIABLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def normalise_variable(text):
    """Clean up a variable name typed by staff.

    Returns (name, None) for a good name, (None, None) for blank
    (meaning "no variable"), or (None, error) if it's not usable.
    Names are lowercase letters, numbers, hyphens and underscores,
    so they can be typed in sticky text as {{name}}.
    """
    name = (text or "").strip().lower()
    if not name:
        return None, None
    if not VARIABLE_RE.match(name):
        return None, (
            "Variable names can only use lowercase letters, numbers, "
            "hyphens and underscores, up to 32 characters — e.g. rules "
            "or shop-info."
        )
    return name, None


def find_saved_by_variable(variable):
    """Look up a saved embed by its variable name.

    Returns (entry_id, entry), or (None, None) if no saved embed
    has that variable. Matching ignores case.
    """
    if not variable:
        return None, None
    wanted = variable.strip().lower()
    for entry_id, entry in load_saved().items():
        if (entry.get("variable") or "").strip().lower() == wanted:
            return entry_id, entry
    return None, None


def list_variables():
    """All variables in use: [(variable, saved embed name)], sorted."""
    pairs = [
        (entry["variable"], entry.get("name", "Untitled embed"))
        for entry in load_saved().values()
        if entry.get("variable")
    ]
    return sorted(pairs)


def inputs_from_embeds(embeds):
    """Rebuild the input dicts from Embed objects (fallback)."""
    inputs = []
    for e in embeds:
        colour = "87B5E0"
        try:
            if e.color is not None:
                colour = f"{e.color.value:06X}"
        except Exception:
            pass
        inputs.append(
            {
                "title": e.title or "",
                "description": e.description or "",
                "colour_hex": colour,
                "image_url": e.image.url or None,
                "thumbnail_url": e.thumbnail.url or None,
                "footer": e.footer.text or None,
                "footer_icon_url": e.footer.icon_url or None,
            }
        )
    return inputs


def build_embed(
    title,
    description,
    colour_hex,
    image_url=None,
    thumbnail_url=None,
    footer=None,
    footer_icon_url=None,
):
    """Build an embed. colour_hex is like '87B5E0' (with or without '#')."""
    colour = 0x87B5E0
    if colour_hex:
        try:
            colour = int(colour_hex.strip().lstrip("#"), 16)
        except ValueError:
            colour = 0x87B5E0
    embed = discord.Embed(
        title=title or None,
        description=description or None,
        color=colour,
    )
    if image_url:
        embed.set_image(url=image_url.strip())
    if thumbnail_url:
        embed.set_thumbnail(url=thumbnail_url.strip())
    if footer or footer_icon_url:
        embed.set_footer(
            text=footer.strip() if footer else None,
            icon_url=footer_icon_url.strip() if footer_icon_url else None,
        )
    return embed


def parse_button(text):
    """'Label, https://...' -> (label, url), or None if it doesn't parse."""
    if not text or "," not in text:
        return None
    label, url = text.split(",", 1)
    label, url = label.strip(), url.strip()
    if not label or not url.startswith("http"):
        return None
    return label, url


def parse_lines(text):
    """'Label: reply' lines -> [{'label': ..., 'reply': ...}]."""
    items = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        label, reply = line.split(":", 1)
        label, reply = label.strip(), reply.strip()
        if label and reply:
            items.append({"label": label, "reply": reply})
    return items


class ResponseButton(discord.ui.Button):
    """A button that replies with a saved message when clicked."""

    def __init__(self, custom_id, label):
        super().__init__(
            label=label, style=discord.ButtonStyle.primary, custom_id=custom_id
        )

    async def callback(self, interaction):
        entry = load_store().get(self.custom_id, {})
        reply = entry.get("reply")
        if not reply:
            await interaction.response.send_message(
                embed=discord.Embed(description="That button isn't set up anymore."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=discord.Embed(description=reply), ephemeral=True
        )


class ResponseSelect(discord.ui.Select):
    """A menu that replies with a saved message for the picked option."""

    def __init__(self, custom_id, placeholder, options):
        opts = [
            discord.SelectOption(label=o["label"], value=o["label"])
            for o in options
        ]
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=opts,
            custom_id=custom_id,
        )

    async def callback(self, interaction):
        entry = load_store().get(self.custom_id, {})
        responses = {o["label"]: o["reply"] for o in entry.get("options", [])}
        reply = responses.get(self.values[0])
        if not reply:
            await interaction.response.send_message(
                embed=discord.Embed(description="That option isn't set up anymore."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=discord.Embed(description=reply), ephemeral=True
        )


class ResponseView(discord.ui.View):
    """Holds the buttons / menu posted with a built embed."""

    def __init__(self, items):
        super().__init__(timeout=None)
        for item in items:
            self.add_item(item)


def build_saved_message(entry, uid):
    """Rebuild a saved embed's message: (embeds, view).

    Buttons and menus get store entries under ids built from uid, so
    they keep working after restarts. Callers that re-post the same
    embed over and over (sticky) should pass a fixed uid so the
    store doesn't fill up with dead entries; one-off sends
    (re-send) pass a fresh uid each time.
    """
    embeds = [build_embed(**inp) for inp in entry.get("inputs", [])]
    store = load_store()
    items = []
    link = entry.get("link_button")
    if link:
        items.append(discord.ui.Button(label=link[0], url=link[1]))
    for i, c in enumerate(entry.get("components", [])):
        if c["kind"] == "button":
            cid = f"resp_btn_{uid}_{i}"
            store[cid] = {"kind": "button", "label": c["label"], "reply": c["reply"]}
            items.append(ResponseButton(cid, c["label"]))
        else:
            cid = f"resp_menu_{uid}"
            store[cid] = {
                "kind": "menu",
                "placeholder": c["placeholder"],
                "options": c["options"],
            }
            items.append(ResponseSelect(cid, c["placeholder"], c["options"]))
    save_store(store)
    return embeds, (ResponseView(items) if items else None)


def setup_embedder(bot):
    drafts = {}  # uid -> {"embeds", "link_button", "components", "channel_id"}

    def summary_text(draft):
        lines = []
        if draft.get("saved_id"):
            lines.append("Editing a saved embed — Send updates the original message.")
        else:
            lines.append(f"Sending to <#{draft['channel_id']}>")
        lines.append(f"Embeds: {len(draft['embeds'])}")
        if draft.get("link_button"):
            lines.append(f"Link button **{draft['link_button'][0]}**")
        for c in draft["components"]:
            if c["kind"] == "button":
                lines.append(f"Button **{c['label']}** → {c['reply']}")
            else:
                opts = ", ".join(o["label"] for o in c["options"])
                lines.append(f"Menu **{c['placeholder']}**: {opts}")
        if not draft["components"]:
            lines.append("No buttons or menus yet.")
        return "\n".join(lines)

    async def refresh_preview(interaction, uid):
        draft = drafts.get(uid)
        if draft is None:
            return
        try:
            await interaction.response.edit_message(
                content=summary_text(draft),
                embeds=draft["embeds"],
                view=BuilderView(uid),
            )
        except Exception:
            await interaction.followup.send(
                content=summary_text(draft),
                embeds=draft["embeds"],
                view=BuilderView(uid),
                ephemeral=True,
            )

    async def expired(interaction):
        await interaction.response.send_message(
            embed=discord.Embed(
                description="This builder session has expired — run /embed again."
            ),
            ephemeral=True,
        )

    class BuilderButton(discord.ui.Button):
        def __init__(self, label, custom_id, action, uid):
            super().__init__(
                label=label, style=discord.ButtonStyle.primary, custom_id=custom_id
            )
            self.action = action
            self.uid = uid

        async def callback(self, interaction):
            if self.uid not in drafts:
                await expired(interaction)
                return
            draft = drafts[self.uid]
            if self.action == "button":
                await interaction.response.send_modal(AddButtonModal(self.uid))
            elif self.action == "menu":
                await interaction.response.send_modal(AddMenuModal(self.uid))
            elif self.action == "embed":
                await interaction.response.send_modal(AddEmbedModal(self.uid))
            elif self.action == "edit":
                if len(draft["embeds"]) == 1:
                    await interaction.response.send_modal(
                        EditEmbedModal(self.uid, 0)
                    )
                else:
                    await interaction.response.send_message(
                        content="Which embed do you want to edit?",
                        view=EditEmbedView(self.uid),
                        ephemeral=True,
                    )
            elif self.action == "footer":
                await interaction.response.send_modal(FooterModal(self.uid))
            elif self.action == "link":
                await interaction.response.send_modal(LinkButtonModal(self.uid))
            elif self.action == "remove":
                if len(draft["embeds"]) <= 1:
                    await interaction.response.send_message(
                        embed=discord.Embed(
                            description="There's only one embed — nothing to remove."
                        ),
                        ephemeral=True,
                    )
                    return
                index = min(
                    draft.get("current", len(draft["embeds"]) - 1),
                    len(draft["embeds"]) - 1,
                )
                draft["embeds"].pop(index)
                inputs = draft.get("inputs")
                if inputs and index < len(inputs):
                    inputs.pop(index)
                draft["current"] = len(draft["embeds"]) - 1
                await refresh_preview(interaction, self.uid)
            else:
                await send_draft(interaction, self.uid)

    class TargetChannelSelect(discord.ui.ChannelSelect):
        def __init__(self, uid):
            super().__init__(
                placeholder="Send to… (default: this channel)",
                channel_types=[
                    discord.ChannelType.text,
                    discord.ChannelType.news,
                    discord.ChannelType.public_thread,
                    discord.ChannelType.private_thread,
                ],
                custom_id=f"eb_channel_{uid}",
                min_values=1,
                max_values=1,
            )
            self.uid = uid

        async def callback(self, interaction):
            draft = drafts.get(self.uid)
            if draft is None:
                await expired(interaction)
                return
            draft["channel_id"] = self.values[0].id
            await refresh_preview(interaction, self.uid)

    class BuilderView(discord.ui.View):
        def __init__(self, uid):
            super().__init__(timeout=None)
            self.add_item(
                BuilderButton("Edit embed", f"eb_edit_{uid}", "edit", uid)
            )
            self.add_item(
                BuilderButton("Footer", f"eb_footer_{uid}", "footer", uid)
            )
            self.add_item(
                BuilderButton("Link button", f"eb_link_{uid}", "link", uid)
            )
            self.add_item(
                BuilderButton(
                    "Add response button", f"eb_add_btn_{uid}", "button", uid
                )
            )
            self.add_item(
                BuilderButton("Add select menu", f"eb_add_menu_{uid}", "menu", uid)
            )
            self.add_item(
                BuilderButton("Add another embed", f"eb_add_emb_{uid}", "embed", uid)
            )
            self.add_item(
                BuilderButton("Remove embed", f"eb_remove_{uid}", "remove", uid)
            )
            self.add_item(BuilderButton("Send", f"eb_send_{uid}", "send", uid))
            self.add_item(TargetChannelSelect(uid))

    class AddButtonModal(discord.ui.Modal, title="Add a response button"):
        label_input = discord.ui.TextInput(label="Button label", max_length=80)
        reply_input = discord.ui.TextInput(
            label="Reply message",
            placeholder="What the bot says back when someone clicks it",
            style=discord.TextStyle.paragraph,
            max_length=1000,
        )

        def __init__(self, uid):
            super().__init__()
            self.uid = uid

        async def on_submit(self, interaction):
            draft = drafts.get(self.uid)
            if draft is None:
                await expired(interaction)
                return
            buttons = [c for c in draft["components"] if c["kind"] == "button"]
            if len(buttons) >= MAX_BUTTONS:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="You've already got 5 buttons — that's the limit."
                    ),
                    ephemeral=True,
                )
                return
            draft["components"].append(
                {
                    "kind": "button",
                    "label": self.label_input.value,
                    "reply": self.reply_input.value,
                }
            )
            await refresh_preview(interaction, self.uid)

    class AddMenuModal(discord.ui.Modal, title="Add a select menu"):
        placeholder_input = discord.ui.TextInput(
            label="Menu placeholder",
            placeholder="e.g. Choose a topic",
            max_length=100,
        )
        options_input = discord.ui.TextInput(
            label="Options — one per line",
            placeholder="Label: reply text",
            style=discord.TextStyle.paragraph,
            max_length=2000,
        )

        def __init__(self, uid):
            super().__init__()
            self.uid = uid

        async def on_submit(self, interaction):
            draft = drafts.get(self.uid)
            if draft is None:
                await expired(interaction)
                return
            if any(c["kind"] == "menu" for c in draft["components"]):
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="There's already a menu on this message — one per message."
                    ),
                    ephemeral=True,
                )
                return
            options = parse_lines(self.options_input.value)[:25]
            if not options:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="Write at least one option as 'Label: reply text'."
                    ),
                    ephemeral=True,
                )
                return
            draft["components"].append(
                {
                    "kind": "menu",
                    "placeholder": self.placeholder_input.value,
                    "options": options,
                }
            )
            await refresh_preview(interaction, self.uid)

    class AddEmbedModal(discord.ui.Modal, title="Add another embed"):
        title_input = discord.ui.TextInput(
            label="Title", placeholder="Embed title", max_length=256, required=False
        )
        description_input = discord.ui.TextInput(
            label="Description",
            placeholder="The main text",
            style=discord.TextStyle.paragraph,
            max_length=4000,
        )
        colour_input = discord.ui.TextInput(
            label="Colour (hex)",
            placeholder="e.g. 87B5E0 — leave blank for blue",
            max_length=7,
            required=False,
        )
        image_input = discord.ui.TextInput(
            label="Image URL (optional)",
            placeholder="https://… — big image at the bottom",
            required=False,
        )
        thumbnail_input = discord.ui.TextInput(
            label="Thumbnail URL (optional)",
            placeholder="https://… — small image top-right",
            required=False,
        )

        def __init__(self, uid):
            super().__init__()
            self.uid = uid

        async def on_submit(self, interaction):
            draft = drafts.get(self.uid)
            if draft is None:
                await expired(interaction)
                return
            if len(draft["embeds"]) >= MAX_EMBEDS:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="That's 10 embeds already — Discord's limit for one message."
                    ),
                    ephemeral=True,
                )
                return
            draft.setdefault("inputs", inputs_from_embeds(draft["embeds"]))
            inp = {
                "title": self.title_input.value,
                "description": self.description_input.value,
                "colour_hex": self.colour_input.value,
                "image_url": self.image_input.value or None,
                "thumbnail_url": self.thumbnail_input.value or None,
                "footer": None,
                "footer_icon_url": None,
            }
            draft["inputs"].append(inp)
            draft["embeds"].append(build_embed(**inp))
            draft["current"] = len(draft["embeds"]) - 1
            await refresh_preview(interaction, self.uid)

    def draft_inputs(draft):
        """The draft's input dicts, rebuilt from embeds if missing."""
        if not draft.get("inputs"):
            draft["inputs"] = inputs_from_embeds(draft["embeds"])
        return draft["inputs"]

    def rebuild_embed(draft, index):
        draft["embeds"][index] = build_embed(**draft_inputs(draft)[index])

    class EditEmbedModal(discord.ui.Modal, title="Edit embed"):
        title_input = discord.ui.TextInput(
            label="Title", placeholder="Embed title", max_length=256, required=False
        )
        description_input = discord.ui.TextInput(
            label="Description",
            placeholder="The main text",
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=False,
        )
        colour_input = discord.ui.TextInput(
            label="Colour (hex)",
            placeholder="e.g. 87B5E0 — leave blank for blue",
            max_length=7,
            required=False,
        )
        image_input = discord.ui.TextInput(
            label="Image URL (optional)",
            placeholder="https://… — big image at the bottom",
            required=False,
        )
        thumbnail_input = discord.ui.TextInput(
            label="Thumbnail URL (optional)",
            placeholder="https://… — small image top-right",
            required=False,
        )

        def __init__(self, uid, index):
            super().__init__()
            self.uid = uid
            self.index = index
            draft = drafts.get(uid)
            if draft is not None:
                inp = draft_inputs(draft)[index]
                self.title_input.default = inp.get("title") or None
                self.description_input.default = inp.get("description") or None
                self.colour_input.default = inp.get("colour_hex") or None
                self.image_input.default = inp.get("image_url") or None
                self.thumbnail_input.default = inp.get("thumbnail_url") or None

        async def on_submit(self, interaction):
            draft = drafts.get(self.uid)
            if draft is None:
                await expired(interaction)
                return
            inp = draft_inputs(draft)[self.index]
            inp.update(
                {
                    "title": self.title_input.value,
                    "description": self.description_input.value,
                    "colour_hex": self.colour_input.value,
                    "image_url": self.image_input.value or None,
                    "thumbnail_url": self.thumbnail_input.value or None,
                }
            )
            rebuild_embed(draft, self.index)
            draft["current"] = self.index
            await refresh_preview(interaction, self.uid)

    class EditEmbedSelect(discord.ui.Select):
        def __init__(self, uid):
            self.uid = uid
            draft = drafts.get(uid, {"inputs": [], "embeds": []})
            inputs = draft.get("inputs") or inputs_from_embeds(
                draft.get("embeds", [])
            )
            options = [
                discord.SelectOption(
                    label=f"Embed {i + 1}: {(inp.get('title') or 'Untitled')}"[:100],
                    value=str(i),
                )
                for i, inp in enumerate(inputs)
            ]
            super().__init__(
                placeholder="Pick an embed to edit…",
                options=options,
                custom_id=f"eb_edit_select_{uid}",
                min_values=1,
                max_values=1,
            )

        async def callback(self, interaction):
            if self.uid not in drafts:
                await expired(interaction)
                return
            await interaction.response.send_modal(
                EditEmbedModal(self.uid, int(self.values[0]))
            )

    class EditEmbedView(discord.ui.View):
        def __init__(self, uid):
            super().__init__(timeout=None)
            self.add_item(EditEmbedSelect(uid))

    class FooterModal(discord.ui.Modal, title="Embed footer"):
        footer_input = discord.ui.TextInput(
            label="Footer text (optional)",
            placeholder="Small text at the very bottom — blank removes it",
            max_length=2048,
            required=False,
        )
        icon_input = discord.ui.TextInput(
            label="Footer icon URL (optional)",
            placeholder="https://… — tiny round icon beside the footer",
            required=False,
        )

        def __init__(self, uid):
            super().__init__()
            self.uid = uid
            draft = drafts.get(uid)
            if draft is not None:
                index = min(
                    draft.get("current", len(draft["embeds"]) - 1),
                    len(draft["embeds"]) - 1,
                )
                inp = draft_inputs(draft)[index]
                self.footer_input.default = inp.get("footer") or None
                self.icon_input.default = inp.get("footer_icon_url") or None

        async def on_submit(self, interaction):
            draft = drafts.get(self.uid)
            if draft is None:
                await expired(interaction)
                return
            index = min(
                draft.get("current", len(draft["embeds"]) - 1),
                len(draft["embeds"]) - 1,
            )
            inp = draft_inputs(draft)[index]
            inp["footer"] = self.footer_input.value or None
            inp["footer_icon_url"] = self.icon_input.value or None
            rebuild_embed(draft, index)
            await refresh_preview(interaction, self.uid)

    class LinkButtonModal(discord.ui.Modal, title="Link button"):
        label_input = discord.ui.TextInput(
            label="Button label (blank removes it)",
            placeholder="e.g. Visit shop",
            max_length=80,
            required=False,
        )
        url_input = discord.ui.TextInput(
            label="URL",
            placeholder="https://…",
            required=False,
        )

        def __init__(self, uid):
            super().__init__()
            self.uid = uid
            draft = drafts.get(uid)
            if draft is not None and draft.get("link_button"):
                self.label_input.default = draft["link_button"][0]
                self.url_input.default = draft["link_button"][1]

        async def on_submit(self, interaction):
            draft = drafts.get(self.uid)
            if draft is None:
                await expired(interaction)
                return
            label = self.label_input.value.strip()
            url = self.url_input.value.strip()
            if label and url.startswith("http"):
                draft["link_button"] = (label, url)
            else:
                draft["link_button"] = None
            await refresh_preview(interaction, self.uid)

    async def send_draft(interaction, uid):
        draft = drafts.get(uid)
        if draft is None:
            await expired(interaction)
            return
        store = load_store()
        items = []
        if draft.get("link_button"):
            label, url = draft["link_button"]
            items.append(discord.ui.Button(label=label, url=url))
        for i, c in enumerate(draft["components"]):
            if c["kind"] == "button":
                cid = f"resp_btn_{uid}_{i}"
                store[cid] = {
                    "kind": "button",
                    "label": c["label"],
                    "reply": c["reply"],
                }
                items.append(ResponseButton(cid, c["label"]))
            else:
                cid = f"resp_menu_{uid}"
                store[cid] = {
                    "kind": "menu",
                    "placeholder": c["placeholder"],
                    "options": c["options"],
                }
                items.append(ResponseSelect(cid, c["placeholder"], c["options"]))
        save_store(store)
        view = ResponseView(items) if items else None
        inputs = draft.get("inputs") or inputs_from_embeds(draft["embeds"])
        link_button = draft.get("link_button")
        saved_id = draft.get("saved_id")
        saved = load_saved()

        # Editing a saved embed: update the original message in place.
        if saved_id and saved_id in saved:
            entry = saved[saved_id]
            try:
                channel = bot.get_channel(entry["channel_id"])
                if channel is None:
                    channel = await bot.fetch_channel(entry["channel_id"])
                msg = await channel.fetch_message(entry["message_id"])
                await msg.edit(embeds=draft["embeds"], view=view)
                entry.update(
                    {
                        "inputs": inputs,
                        "link_button": list(link_button) if link_button else None,
                        "components": draft["components"],
                    }
                )
                save_saved(saved)
                drafts.pop(uid, None)
                try:
                    await interaction.response.edit_message(
                        content="Embed updated!", embeds=[], view=None
                    )
                except Exception:
                    await interaction.followup.send(
                        embed=discord.Embed(description="Embed updated!"),
                        ephemeral=True,
                    )
                return
            except Exception:
                pass  # original message is gone — send a fresh one instead

        target = bot.get_channel(draft["channel_id"])
        if target is None:
            try:
                target = await bot.fetch_channel(draft["channel_id"])
            except Exception:
                target = interaction.channel
        msg = await target.send(embeds=draft["embeds"], view=view)
        # Save (or update) the template so it can be re-sent or edited.
        name = (
            (inputs[0].get("title") or "Untitled embed")[:80]
            if inputs
            else "Untitled embed"
        )
        if saved_id and saved_id in saved:
            entry = saved[saved_id]
            entry.update(
                {
                    "name": name,
                    "inputs": inputs,
                    "link_button": list(link_button) if link_button else None,
                    "components": draft["components"],
                    "channel_id": target.id,
                    "message_id": msg.id,
                }
            )
        else:
            saved_id = uuid.uuid4().hex[:8]
            saved[saved_id] = {
                "name": name,
                "inputs": inputs,
                "link_button": list(link_button) if link_button else None,
                "components": draft["components"],
                "channel_id": target.id,
                "message_id": msg.id,
                "by": interaction.user.id,
                "created_at": int(time.time()),
            }
            # Keep only the newest MAX_SAVED templates.
            if len(saved) > MAX_SAVED:
                oldest = sorted(
                    saved.items(), key=lambda kv: kv[1].get("created_at", 0)
                )
                for key, _ in oldest[: len(saved) - MAX_SAVED]:
                    saved.pop(key, None)
        save_saved(saved)
        drafts.pop(uid, None)
        try:
            await interaction.response.edit_message(
                content="Embed sent and saved! Find it again with /embeds.",
                embeds=[],
                view=None,
            )
        except Exception:
            await interaction.followup.send(
                embed=discord.Embed(description="Embed sent and saved!"),
                ephemeral=True,
            )

    class EmbedModal(discord.ui.Modal, title="Build an embed"):
        title_input = discord.ui.TextInput(
            label="Title", placeholder="Embed title", max_length=256, required=False
        )
        description_input = discord.ui.TextInput(
            label="Description",
            placeholder="The main text",
            style=discord.TextStyle.paragraph,
            max_length=4000,
        )
        colour_input = discord.ui.TextInput(
            label="Colour (hex)",
            placeholder="e.g. 87B5E0 — leave blank for blue",
            max_length=7,
            required=False,
        )
        image_input = discord.ui.TextInput(
            label="Image URL (optional)",
            placeholder="https://… — big image at the bottom",
            required=False,
        )
        thumbnail_input = discord.ui.TextInput(
            label="Thumbnail URL (optional)",
            placeholder="https://… — small image top-right",
            required=False,
        )

        async def on_submit(self, interaction):
            inp = {
                "title": self.title_input.value,
                "description": self.description_input.value,
                "colour_hex": self.colour_input.value,
                "image_url": self.image_input.value or None,
                "thumbnail_url": self.thumbnail_input.value or None,
                "footer": None,
                "footer_icon_url": None,
            }
            uid = uuid.uuid4().hex[:8]
            drafts[uid] = {
                "embeds": [build_embed(**inp)],
                "inputs": [inp],
                "link_button": None,
                "components": [],
                "channel_id": interaction.channel.id,
                "current": 0,
            }
            await interaction.response.send_message(
                content=summary_text(drafts[uid]),
                embeds=drafts[uid]["embeds"],
                view=BuilderView(uid),
                ephemeral=True,
            )

    @bot.tree.command(
        name="embed", description="Build and send custom embeds to any channel"
    )
    async def embed(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=discord.Embed(description="Use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need Manage Messages to use the embed builder."
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(EmbedModal())

    def saved_entries():
        """Saved templates, newest first."""
        return sorted(
            load_saved().items(),
            key=lambda kv: kv[1].get("created_at", 0),
            reverse=True,
        )

    def saved_page_count():
        count = len(load_saved())
        return max(1, (count + SAVED_PAGE_SIZE - 1) // SAVED_PAGE_SIZE)

    def saved_list_embed(guild, page=0):
        """The embed listing one page of saved templates."""
        saved = load_saved()
        pages = saved_page_count()
        page = max(0, min(page, pages - 1))
        title = "Saved embeds"
        if pages > 1:
            title += f" (page {page + 1} of {pages})"
        embed = discord.Embed(title=title, color=0x84A5BF)
        if not saved:
            embed.description = (
                "Nothing saved yet — build one with /embed and it will be "
                "saved automatically."
            )
            return embed
        entries = saved_entries()[
            page * SAVED_PAGE_SIZE : (page + 1) * SAVED_PAGE_SIZE
        ]
        for entry_id, entry in entries:
            channel = guild.get_channel(entry.get("channel_id", 0)) if guild else None
            where = channel.mention if channel is not None else "unknown channel"
            label = entry.get("name", "Untitled embed")
            if entry.get("variable"):
                label += "  {{" + entry["variable"] + "}}"
            embed.add_field(
                name=label,
                value=f"{len(entry.get('inputs', []))} embed(s) · sent to {where}",
                inline=False,
            )
        embed.set_footer(text=f"{len(saved)} saved · newest first")
        return embed

    def saved_detail_embed(guild, entry, target_channel_id):
        """Detail embed for one saved template, incl. where re-send goes."""
        detail = discord.Embed(
            title=entry.get("name", "Untitled embed"), color=0x84A5BF
        )
        channel = guild.get_channel(entry.get("channel_id", 0)) if guild else None
        detail.add_field(
            name="Sent to",
            value=channel.mention if channel is not None else "unknown channel",
            inline=True,
        )
        detail.add_field(
            name="Embeds", value=str(len(entry.get("inputs", []))), inline=True
        )
        detail.add_field(
            name="Buttons / menus",
            value=str(len(entry.get("components", []))),
            inline=True,
        )
        variable = entry.get("variable")
        detail.add_field(
            name="Variable",
            value="{{" + variable + "}}" if variable else "not set",
            inline=True,
        )
        if target_channel_id:
            target = guild.get_channel(target_channel_id) if guild else None
            where = target.mention if target is not None else "the picked channel"
        else:
            where = "same channel as before"
        detail.add_field(name="Re-send to", value=where, inline=True)
        return detail

    class SavedChannelSelect(discord.ui.ChannelSelect):
        def __init__(self):
            super().__init__(
                placeholder="Re-send to… (default: original channel)",
                channel_types=[
                    discord.ChannelType.text,
                    discord.ChannelType.news,
                    discord.ChannelType.public_thread,
                    discord.ChannelType.private_thread,
                ],
                custom_id="saved_channel_select",
                min_values=1,
                max_values=1,
            )

        async def callback(self, interaction):
            view = self.view
            view.target_channel_id = self.values[0].id
            entry = load_saved().get(view.selected_id) if view.selected_id else None
            if entry is not None:
                await interaction.response.edit_message(
                    content="What do you want to do with this one?",
                    embed=saved_detail_embed(
                        interaction.guild, entry, view.target_channel_id
                    ),
                    view=view,
                )
            else:
                await interaction.response.edit_message(
                    content=f"Re-send will go to <#{view.target_channel_id}>. Pick a saved embed:",
                    embed=saved_list_embed(interaction.guild, view.page),
                    view=view,
                )

    class SetVariableModal(discord.ui.Modal, title="Set embed variable"):
        variable_input = discord.ui.TextInput(
            label="Variable name",
            placeholder="e.g. rules — then use {{rules}} in sticky. Blank = no variable",
            max_length=32,
            required=False,
        )

        def __init__(self, view):
            super().__init__()
            self.view_ref = view
            entry = load_saved().get(view.selected_id) or {}
            if entry.get("variable"):
                self.variable_input.default = entry["variable"]

        async def on_submit(self, interaction):
            view = self.view_ref
            saved = load_saved()
            entry = saved.get(view.selected_id)
            if entry is None:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="That embed isn't saved anymore."
                    ),
                    ephemeral=True,
                )
                return
            name, error = normalise_variable(self.variable_input.value)
            if error:
                await interaction.response.send_message(
                    embed=discord.Embed(description=error), ephemeral=True
                )
                return
            if name:
                other_id, other = find_saved_by_variable(name)
                if other is not None and other_id != view.selected_id:
                    await interaction.response.send_message(
                        embed=discord.Embed(
                            description=(
                                "{{" + name + "}} is already used by **"
                                + other.get("name", "Untitled embed")
                                + "** — clear it there first, or pick another name."
                            )
                        ),
                        ephemeral=True,
                    )
                    return
            entry["variable"] = name
            save_saved(saved)
            message = (
                "Variable set — use {{" + name + "}} in /stickysetup text."
                if name
                else "Variable cleared."
            )
            try:
                await interaction.response.edit_message(
                    content=message,
                    embed=saved_detail_embed(
                        interaction.guild, entry, view.target_channel_id
                    ),
                    view=view,
                )
            except Exception:
                await interaction.followup.send(
                    embed=discord.Embed(description=message), ephemeral=True
                )

    class SavedEmbedSelect(discord.ui.Select):
        def __init__(self, page=0):
            entries = saved_entries()[
                page * SAVED_PAGE_SIZE : (page + 1) * SAVED_PAGE_SIZE
            ]
            options = [
                discord.SelectOption(
                    label=(entry.get("name", "Untitled embed") or "Untitled embed")[
                        :100
                    ],
                    value=entry_id,
                )
                for entry_id, entry in entries
            ]
            super().__init__(
                placeholder="Pick a saved embed…",
                options=options,
                custom_id="saved_embed_select",
                min_values=1,
                max_values=1,
            )

        async def callback(self, interaction):
            view = self.view
            view.selected_id = self.values[0]
            saved = load_saved()
            entry = saved.get(view.selected_id)
            if entry is None:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="That embed isn't saved anymore."
                    ),
                    ephemeral=True,
                )
                return
            await interaction.response.edit_message(
                content="What do you want to do with this one?",
                embed=saved_detail_embed(
                    interaction.guild, entry, view.target_channel_id
                ),
                view=view,
            )

    class SavedActionButton(discord.ui.Button):
        def __init__(self, label, action):
            super().__init__(
                label=label,
                style=discord.ButtonStyle.primary,
                custom_id=f"saved_{action}",
            )
            self.action = action

        async def callback(self, interaction):
            view = self.view
            if not view.selected_id:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="Pick a saved embed from the menu first."
                    ),
                    ephemeral=True,
                )
                return
            saved = load_saved()
            entry = saved.get(view.selected_id)
            if entry is None:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="That embed isn't saved anymore."
                    ),
                    ephemeral=True,
                )
                return
            if self.action == "delete":
                saved.pop(view.selected_id, None)
                save_saved(saved)
                await interaction.response.edit_message(
                    content="Deleted. Here's what's left:",
                    embed=saved_list_embed(interaction.guild, view.page),
                    view=SavedEmbedView(view.page),
                )
                return
            if self.action == "variable":
                await interaction.response.send_modal(SetVariableModal(view))
                return
            if self.action == "resend":
                # Send to the picked channel, or the original if none picked.
                target_id = view.target_channel_id or entry.get("channel_id", 0)
                target = bot.get_channel(target_id)
                if target is None:
                    try:
                        target = await bot.fetch_channel(target_id)
                    except Exception:
                        target = interaction.channel
                embeds, msg_view = build_saved_message(
                    entry, uuid.uuid4().hex[:8]
                )
                msg = await target.send(embeds=embeds, view=msg_view)
                entry["channel_id"] = target.id
                entry["message_id"] = msg.id
                save_saved(saved)
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description=f"Re-sent to {target.mention}."
                    ),
                    ephemeral=True,
                )
                return
            # edit: load the template into the builder
            uid = uuid.uuid4().hex[:8]
            inputs = [dict(inp) for inp in entry.get("inputs", [])]
            drafts[uid] = {
                "embeds": [build_embed(**inp) for inp in inputs],
                "inputs": inputs,
                "link_button": tuple(entry["link_button"])
                if entry.get("link_button")
                else None,
                "components": [dict(c) for c in entry.get("components", [])],
                "channel_id": entry.get("channel_id") or interaction.channel.id,
                "saved_id": view.selected_id,
            }
            await interaction.response.send_message(
                content=f"Editing **{entry.get('name', 'Untitled embed')}** — change what you like, then press Send to update the original message.",
                embeds=drafts[uid]["embeds"],
                view=BuilderView(uid),
                ephemeral=True,
            )

    class SavedPageButton(discord.ui.Button):
        def __init__(self, label, action, page, disabled):
            super().__init__(
                label=label,
                style=discord.ButtonStyle.secondary,
                custom_id=f"saved_page_{action}",
                disabled=disabled,
            )
            self.page = page

        async def callback(self, interaction):
            await interaction.response.edit_message(
                content="Pick a saved embed:",
                embed=saved_list_embed(interaction.guild, self.page),
                view=SavedEmbedView(self.page),
            )

    class SavedEmbedView(discord.ui.View):
        def __init__(self, page=0):
            super().__init__(timeout=None)
            self.selected_id = None
            self.target_channel_id = None
            pages = saved_page_count()
            self.page = max(0, min(page, pages - 1))
            if load_saved():
                self.add_item(SavedEmbedSelect(self.page))
                self.add_item(SavedChannelSelect())
            self.add_item(SavedActionButton("Re-send", "resend"))
            self.add_item(SavedActionButton("Edit", "edit"))
            self.add_item(SavedActionButton("Set variable", "variable"))
            self.add_item(SavedActionButton("Delete", "delete"))
            if pages > 1:
                self.add_item(
                    SavedPageButton(
                        "◀ Prev", "prev", self.page - 1, self.page == 0
                    )
                )
                self.add_item(
                    SavedPageButton(
                        "Next ▶", "next", self.page + 1, self.page >= pages - 1
                    )
                )

    @bot.tree.command(
        name="embeds",
        description="Saved embeds — re-send to any channel, edit, set a variable, delete",
    )
    async def embeds(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=discord.Embed(description="Use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need Manage Messages to manage saved embeds."
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=saved_list_embed(interaction.guild),
            view=SavedEmbedView(),
            ephemeral=True,
        )

    # Re-register saved buttons and menus after a restart so they keep working.
    for cid, entry in load_store().items():
        if entry.get("kind") == "button":
            bot.add_view(ResponseView([ResponseButton(cid, entry["label"])]))
        elif entry.get("kind") == "menu":
            bot.add_view(
                ResponseView(
                    [ResponseSelect(cid, entry["placeholder"], entry["options"])]
                )
            )
