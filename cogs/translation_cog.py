import asyncio
import io
import json
import logging

import discord
from discord import app_commands
from discord.ext import commands
from openai import APIStatusError, APITimeoutError, RateLimitError

from models import GuildModel, MessageMappingModel
from repository import (
    guild_repository,
    message_mapping_repository,
    translation_channel_repository,
)
from repository.db import async_session
from services.interactions import (
    MappingRef,
    ParentMessage,
    build_reply_content,
    can_use_webhook,
    parse_reply_translation,
    plan_attachments,
    plan_delete,
    plan_reply,
    plan_sticker_embeds,
    resolve_reaction_targets,
    should_process_message,
    should_remove_reaction,
)
from services.languages import is_valid_language
from services.planner import ChannelConfig, group_by_language, plan_fanout

TRANSLATE_PROMPT = (
    "You are a translation engine. Translate into {language}. "
    "Preserve mentions, links, custom emoji, code blocks, and tone. "
    "Return only the translation."
)
REPLY_PROMPT = (
    "You are a translation engine. Translate the JSON fields into {language}. "
    "Keep the key 'quote' for the quoted parent and 'reply' for the reply. "
    "Preserve mentions, links, custom emoji, code blocks, and tone. "
    "Return only a JSON object with keys quote and reply."
)


class TranslationCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.client = bot.openai_client
        self.model = getattr(bot, "opencode_model", "deepseek-v4.1-flash")
        self.webhook_cache: dict[tuple[int, int], discord.Webhook] = {}
        self.own_webhook_ids: dict[int, set[int]] = {}
        self.pending_tasks: set[asyncio.Task] = set()

    def _spawn(self, coroutine) -> None:
        task = asyncio.create_task(coroutine)
        self.pending_tasks.add(task)
        task.add_done_callback(self.pending_tasks.discard)

    async def _own_webhook_ids(self, channel) -> set[int]:
        channel_id = getattr(channel, "id", None)
        if channel_id is None:
            return set()
        if channel_id in self.own_webhook_ids:
            return self.own_webhook_ids[channel_id]
        ids: set[int] = set()
        try:
            for webhook in await channel.webhooks():
                if webhook.user == self.bot.user:
                    ids.add(webhook.id)
        except (discord.Forbidden, discord.HTTPException, AttributeError):
            pass
        self.own_webhook_ids[channel_id] = ids
        return ids

    async def _is_own_message(self, message) -> bool:
        author = getattr(message, "author", None)
        if getattr(author, "id", None) == getattr(self.bot.user, "id", None):
            return True
        webhook_id = getattr(message, "webhook_id", None)
        if webhook_id is None:
            return False
        return webhook_id in await self._own_webhook_ids(getattr(message, "channel", None))

    @staticmethod
    def _should_process(message: discord.Message) -> bool:
        return should_process_message(
            is_dm=message.guild is None,
            is_bot=message.author.bot,
            is_webhook=message.webhook_id is not None,
            is_system=message.is_system(),
            is_thread=isinstance(message.channel, discord.Thread),
            has_text=bool(message.content and message.content.strip()),
            has_attachments=bool(message.attachments),
            has_stickers=bool(message.stickers),
        )

    @staticmethod
    def _configs(rows) -> list[ChannelConfig]:
        return [
            {
                "channel_id": row.id,
                "guild_id": row.guild_id,
                "language": row.language,
            }
            for row in rows
        ]

    async def _completion(self, system: str, user: str, **kwargs) -> str:
        error = None
        for _ in range(2):
            try:
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    reasoning_effort="low",
                    timeout=20.0,
                    **kwargs,
                )
                return (response.choices[0].message.content or "").strip()
            except (TimeoutError, APITimeoutError, RateLimitError) as exc:
                error = exc
            except APIStatusError as exc:
                if exc.status_code < 500:
                    raise
                error = exc
        raise error

    async def _translate(self, text: str, language: str) -> str:
        return await self._completion(TRANSLATE_PROMPT.format(language=language), text)

    async def _translate_reply(
        self, reply_text: str, parent_text: str, language: str
    ) -> dict[str, str]:
        payload = json.dumps({"reply": reply_text, "parent": parent_text})
        try:
            response = await self._completion(
                REPLY_PROMPT.format(language=language),
                payload,
                response_format={"type": "json_object"},
            )
            parsed = parse_reply_translation(json.loads(response))
            if parsed is not None:
                return parsed
        except (ValueError, TypeError) as exc:
            logging.warning("Reply translation was not structured, using fallback: %s", exc)
        return {
            "quote": await self._translate(parent_text, language) if parent_text else "",
            "reply": await self._translate(reply_text, language) if reply_text else "",
        }

    async def _build_content(
        self, message: discord.Message, parent: ParentMessage | None, language: str
    ) -> str:
        text = message.content.strip()
        if parent is not None:
            translated = await self._translate_reply(
                text, plan_reply(parent)["parent_text"], language
            )
            return build_reply_content(parent, translated)
        translated_text = await self._translate(text, language) if text else ""
        if message.reference is not None:
            return plan_reply(None)["quote_prefix"] + translated_text
        return translated_text

    async def _fetch_parent(self, message: discord.Message) -> ParentMessage | None:
        if message.reference is None or message.reference.message_id is None:
            return None
        try:
            parent = await message.channel.fetch_message(message.reference.message_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
            logging.info("Referenced message unavailable: %s", exc)
            return None
        return {
            "id": parent.id,
            "channel_id": parent.channel.id,
            "guild_id": message.guild.id,
            "author_name": parent.author.display_name,
            "content": parent.content,
        }

    async def _attachment_payloads(self, message: discord.Message, guild: discord.Guild):
        attachments = [
            {
                "url": str(attachment.url),
                "filename": attachment.filename,
                "size": attachment.size,
            }
            for attachment in message.attachments
        ]
        plan = plan_attachments(attachments, guild.filesize_limit)
        accepted_urls = {item["url"] for item in plan["files"]}
        for item in plan["skipped"]:
            logging.warning("Skipping oversized attachment %s (%s bytes)", item["filename"], item["size"])
        return [
            (attachment.filename, await attachment.read())
            for attachment in message.attachments
            if str(attachment.url) in accepted_urls
        ]

    @staticmethod
    def _sticker_embeds(message: discord.Message):
        stickers = [
            {"name": sticker.name, "image_url": getattr(sticker, "url", None)}
            for sticker in message.stickers
        ]
        stickers = [sticker for sticker in stickers if sticker["image_url"]]
        return [
            discord.Embed.from_dict(embed)
            for embed in plan_sticker_embeds(stickers, message.author.display_name)
        ]

    async def _webhook_for(
        self, channel: discord.TextChannel, guild: discord.Guild
    ) -> discord.Webhook:
        key = (guild.id, channel.id)
        if key in self.webhook_cache:
            return self.webhook_cache[key]
        for webhook in await channel.webhooks():
            if webhook.user == self.bot.user and webhook.token:
                self.webhook_cache[key] = webhook
                return webhook
        webhook = await channel.create_webhook(name="Namu Translator")
        self.webhook_cache[key] = webhook
        return webhook

    @staticmethod
    def _files(payloads):
        return [discord.File(io.BytesIO(data), filename=name) for name, data in payloads]

    async def _deliver(
        self,
        message: discord.Message,
        guild: discord.Guild,
        channel_id: int,
        language: str,
        content: str,
        payloads,
        embeds,
    ) -> None:
        channel = guild.get_channel(channel_id) or self.bot.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            return
        async with async_session() as session:
            existing = await message_mapping_repository.get_mapping_by_original_and_channel(
                session, message.id, channel_id
            )
        if existing is not None:
            return

        allowed_mentions = discord.AllowedMentions.none()
        try:
            if not can_use_webhook(channel.permissions_for(guild.me).value):
                raise discord.Forbidden(None, "Manage Webhooks missing")
            webhook = await self._webhook_for(channel, guild)
            sent = await webhook.send(
                content=content or None,
                embeds=embeds,
                files=self._files(payloads),
                username=message.author.display_name,
                avatar_url=message.author.display_avatar.url,
                allowed_mentions=allowed_mentions,
                wait=True,
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            logging.warning("Webhook fallback in channel %s: %s", channel_id, exc)
            fallback_content = f"**{message.author.display_name}**"
            if content:
                fallback_content += f"\n{content}"
            sent = await channel.send(
                content=fallback_content,
                embeds=embeds,
                files=self._files(payloads),
                allowed_mentions=allowed_mentions,
            )

        mapping = MessageMappingModel(
            guild_id=guild.id,
            original_message_id=message.id,
            original_channel_id=message.channel.id,
            translated_message_id=sent.id,
            translation_channel_id=channel_id,
            language=language,
        )
        async with async_session() as session:
            session.add(mapping)
            await session.commit()
        self._spawn(self._copy_reactions(message.id, sent.id, message.guild.id))

    async def _mapping_refs(self, message_id: int) -> list[MappingRef]:
        async with async_session() as session:
            mappings = await message_mapping_repository.get_mappings_by_message_id(
                session, message_id
            )
        return [
            {
                "id": mapping.id,
                "original_message_id": mapping.original_message_id,
                "original_channel_id": mapping.original_channel_id,
                "translated_message_id": mapping.translated_message_id,
                "translation_channel_id": mapping.translation_channel_id,
            }
            for mapping in mappings
        ]

    async def _reaction_targets(self, message_id: int):
        return resolve_reaction_targets(await self._mapping_refs(message_id), message_id)

    async def _apply_reactions(self, message_id: int, emoji, remove: bool) -> None:
        for target in await self._reaction_targets(message_id):
            channel = self.bot.get_channel(target["channel_id"])
            if channel is None:
                continue
            try:
                message = await channel.fetch_message(target["message_id"])
                if remove:
                    await message.remove_reaction(emoji, channel.guild.me)
                else:
                    await message.add_reaction(emoji)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
                logging.warning("Cannot mirror emoji %s on message %s: %s", emoji, target["message_id"], exc)

    async def _copy_reactions(self, original_id: int, translated_id: int, guild_id: int) -> None:
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return
        async with async_session() as session:
            mappings = await message_mapping_repository.get_mappings_by_original_message_id(
                session, original_id
            )
        translated_channel_id = next(
            (m.translation_channel_id for m in mappings if m.translated_message_id == translated_id),
            None,
        )
        if translated_channel_id is None:
            return
        translated_channel = guild.get_channel(translated_channel_id)
        if not isinstance(translated_channel, discord.TextChannel):
            return
        original_channel = guild.get_channel(
            next((m.original_channel_id for m in mappings), -1)
        )
        if original_channel is None:
            return
        try:
            original = await original_channel.fetch_message(original_id)
            translated = await translated_channel.fetch_message(translated_id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
            logging.info("Cannot copy reactions: %s", exc)
            return
        for reaction in original.reactions:
            try:
                await translated.add_reaction(reaction.emoji)
            except (discord.Forbidden, discord.HTTPException) as exc:
                logging.warning("Cannot add emoji %s to translated message: %s", reaction.emoji, exc)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not self._should_process(message):
            return
        guild = message.guild
        if guild is None:
            return
        async with async_session() as session:
            rows = await translation_channel_repository.get_translation_channel_by_guild_id(
                session, guild.id
            )
        configs = self._configs(rows)
        source = message.channel.id
        if not any(config["channel_id"] == source for config in configs):
            return
        plan = plan_fanout(configs, source)
        if not plan["targets"]:
            return

        parent = await self._fetch_parent(message)
        payloads = await self._attachment_payloads(message, guild)
        embeds = self._sticker_embeds(message)
        for unit in group_by_language(plan["targets"], message.content):
            try:
                content = await self._build_content(message, parent, unit["language"])
            except Exception as exc:
                logging.exception("Translation to %s failed: %s", unit["language"], exc)
                continue
            if len(content) > 2000:
                logging.warning("Truncating translation to 2000 characters for message %s", message.id)
                # shortcut: Discord caps content at 2000 characters; split into
                # follow-up messages or use a paste service when longer output is needed.
                content = content[:2000]
            for channel_id in unit["channel_ids"]:
                try:
                    await self._deliver(
                        message, guild, channel_id, unit["language"], content, payloads, embeds
                    )
                except Exception as exc:
                    logging.exception("Delivery to channel %s failed: %s", channel_id, exc)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if before.author.bot or after.author.bot or before.content == after.content:
            return
        if after.guild is None or after.webhook_id is not None or isinstance(after.channel, discord.Thread):
            return
        async with async_session() as session:
            mappings = await message_mapping_repository.get_mappings_by_original_message_id(
                session, before.id
            )
        if not mappings:
            return
        parent = await self._fetch_parent(after)
        async with async_session() as session:
            rows = await translation_channel_repository.get_translation_channel_by_guild_id(
                session, after.guild.id
            )
        languages = {row.id: row.language for row in rows}
        for mapping in mappings:
            try:
                language = mapping.language or languages.get(mapping.translation_channel_id, "")
                content = await self._build_content(after, parent, language)
                if len(content) > 2000:
                    # shortcut: Discord caps content at 2000 characters; split into
                # follow-up messages or use a paste service when longer output is needed.
                    content = content[:2000]
                channel = self.bot.get_channel(mapping.translation_channel_id)
                if not isinstance(channel, discord.TextChannel):
                    continue
                try:
                    webhook = await self._webhook_for(channel, after.guild)
                    await webhook.edit_message(mapping.translated_message_id, content=content)
                except (discord.Forbidden, discord.HTTPException):
                    edited = await channel.fetch_message(mapping.translated_message_id)
                    await edited.edit(content=content)
            except Exception as exc:
                logging.exception("Edit sync failed for mapping %s: %s", mapping.id, exc)

    async def _delete_translations(self, mappings, deleted_ids, guild) -> None:
        plan = plan_delete(mappings, deleted_ids)
        by_id = {mapping["id"]: mapping for mapping in mappings}
        for mapping_id in plan["mapping_ids"]:
            mapping = by_id.get(mapping_id)
            if mapping is None or mapping["translated_message_id"] not in plan["translated_message_ids"]:
                continue
            channel = self.bot.get_channel(mapping["translation_channel_id"])
            if not isinstance(channel, discord.TextChannel):
                continue
            try:
                webhook = await self._webhook_for(channel, guild)
                await webhook.delete_message(mapping["translated_message_id"])
            except Exception as exc:
                logging.warning("Cannot delete translated message %s: %s", mapping["translated_message_id"], exc)
        async with async_session() as session:
            await message_mapping_repository.delete_mappings_by_ids(session, plan["mapping_ids"])
            await session.commit()

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.guild is None or message.author.bot:
            return
        mappings = await self._mapping_refs(message.id)
        if mappings:
            await self._delete_translations(mappings, [message.id], message.guild)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages):
        if not messages:
            return
        ids = [message.id for message in messages]
        guild = messages[0].guild
        async with async_session() as session:
            rows = await message_mapping_repository.get_mappings_by_message_ids(session, ids)
        mappings = [
            {
                "id": row.id,
                "original_message_id": row.original_message_id,
                "original_channel_id": row.original_channel_id,
                "translated_message_id": row.translated_message_id,
                "translation_channel_id": row.translation_channel_id,
            }
            for row in rows
        ]
        if mappings and guild is not None:
            await self._delete_translations(mappings, ids, guild)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        async with async_session() as session:
            await translation_channel_repository.delete_translation_channel(session, channel.id)
            await session.commit()
        for key in list(self.webhook_cache):
            if key[1] == channel.id:
                del self.webhook_cache[key]
        self.own_webhook_ids.pop(channel.id, None)

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction: discord.Reaction, user):
        if user == self.bot.user or await self._is_own_message(reaction.message):
            return
        self._spawn(self._apply_reactions(reaction.message.id, reaction.emoji, remove=False))

    @commands.Cog.listener()
    async def on_reaction_remove(self, reaction: discord.Reaction, user):
        if user == self.bot.user or await self._is_own_message(reaction.message):
            return
        self._spawn(self._mirror_reaction_removal(reaction))

    async def _mirror_reaction_removal(self, reaction: discord.Reaction) -> None:
        channel = reaction.message.channel
        try:
            message = await channel.fetch_message(reaction.message.id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
            logging.info("Cannot fetch message for reaction removal: %s", exc)
            return
        found = next(
            (item for item in message.reactions if str(item.emoji) == str(reaction.emoji)),
            None,
        )
        users = [user async for user in found.users()] if found is not None else []
        if should_remove_reaction([user.id for user in users], self.bot.user.id):
            await self._apply_reactions(message.id, reaction.emoji, remove=True)

    @commands.Cog.listener()
    async def on_reaction_clear(self, message: discord.Message, reactions):
        if await self._is_own_message(message):
            return
        for reaction in reactions:
            self._spawn(self._apply_reactions(message.id, reaction.emoji, remove=True))

    @commands.Cog.listener()
    async def on_reaction_clear_emoji(self, reaction: discord.Reaction):
        if await self._is_own_message(reaction.message):
            return
        self._spawn(self._apply_reactions(reaction.message.id, reaction.emoji, remove=True))

    @app_commands.command(
        name="add_translation_channel",
        description="Add a channel as a translation channel",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def add_translation_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        language: str,
    ):
        if not is_valid_language(language):
            await interaction.response.send_message(f"Unknown language: {language}", ephemeral=True)
            return
        async with async_session() as session:
            guild = await guild_repository.get_guild_by_id(session, interaction.guild_id)
            if guild is None:
                guild = GuildModel(id=interaction.guild_id, name=interaction.guild.name)
                await guild_repository.add_guild(session, guild)
            await translation_channel_repository.upsert_translation_channel(
                session, channel.id, guild.id, language
            )
            await session.commit()
        await interaction.response.send_message(
            f"{channel.mention} added as a translation channel for `{language}`"
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(TranslationCog(bot))
