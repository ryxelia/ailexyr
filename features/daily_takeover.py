import datetime
import json
import logging
from os import environ, replace
import random
from typing import TypedDict, cast

from discord import Member, Message, NotFound, Object, PermissionOverwrite, Role, TextChannel
from discord.ext.commands import Bot, Cog
from discord.ext.tasks import loop


log = logging.getLogger(__name__)

TAKEOVER_FILE_PATH: str = environ["TAKEOVER_FILE_PATH"]
TAKEOVER_CHANNEL_ID: int = int(environ["TAKEOVER_CHANNEL_ID"])
TAKEOVER_GUILD_ID: int = int(environ["TAKEOVER_GUILD_ID"])
TAKEOVER_COOLDOWN_DAYS: int = int(environ.get("TAKEOVER_COOLDOWN_DAYS", 7))


class TakeOverData(TypedDict):
    last_takeover: float  # unix timestamp (seconds)
    eligible_users: list[int]  # user ids in list
    recent_winners: dict[str, float]  # user id -> unix timestamp (seconds)


def _is_role(target: object) -> bool:
    # uncached roles come back as Object(type=Role)
    return isinstance(target, Role) or (isinstance(target, Object) and target.type is Role)


class DailyTakeover(Cog):
    def __init__(self, bot: Bot) -> None:
        self.bot: Bot = bot
        self._data: TakeOverData | None = None

    async def cog_load(self) -> None:
        self.looper.start()
        return await super().cog_load()

    async def cog_unload(self) -> None:
        self.looper.stop()
        return await super().cog_unload()

    def _write_takeover_data(self, data: TakeOverData) -> None:
        self._data = data
        # write to a temp file and swap it in, so a crash mid-write can't corrupt the data
        tmp_path = f"{TAKEOVER_FILE_PATH}.tmp"
        with open(tmp_path, "w") as fp:
            json.dump(
                obj=data,
                fp=fp,
            )
        replace(tmp_path, TAKEOVER_FILE_PATH)

    def _get_takeover_data(self) -> TakeOverData:
        # only read the file once, after that the data lives in memory
        if self._data is not None:
            return self._data

        data: TakeOverData | None = None
        try:
            with open(TAKEOVER_FILE_PATH, "r") as fp:
                try:
                    data = json.load(fp)
                except json.decoder.JSONDecodeError:
                    pass
        except FileNotFoundError:
            pass

        current_date = datetime.datetime.now(tz=datetime.timezone.utc)
        clean_data = TakeOverData(
            last_takeover=current_date.timestamp(),
            eligible_users=[],
            recent_winners={},
        )

        if data is None:
            data = clean_data
            self._write_takeover_data(clean_data)
        elif "recent_winners" not in data:
            data["recent_winners"] = {}

        self._data = data
        return data

    async def _check_takeover(self) -> None:
        data = self._get_takeover_data()

        current_date = datetime.datetime.now(tz=datetime.timezone.utc)
        last_takeover_date = datetime.datetime.fromtimestamp(
            timestamp=data["last_takeover"],
            tz=datetime.timezone.utc,
        )

        if last_takeover_date.date() == current_date.date():
            return

        # time for new takeover
        cutoff = current_date.date() - datetime.timedelta(days=TAKEOVER_COOLDOWN_DAYS)
        recent_winners = {
            user_id: ts
            for user_id, ts in data["recent_winners"].items()
            if datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).date() > cutoff
        }

        eligible_member: Member | None = None
        guild = (
            self.bot.get_guild(TAKEOVER_GUILD_ID)
            or await self.bot.fetch_guild(TAKEOVER_GUILD_ID)
        )
        # try everyone off cooldown first, then fall back to people on cooldown
        fresh = [
            user_id for user_id in data["eligible_users"]
            if str(user_id) not in recent_winners
        ]
        on_cooldown = [
            user_id for user_id in data["eligible_users"]
            if str(user_id) in recent_winners
        ]
        random.shuffle(fresh)
        random.shuffle(on_cooldown)
        for eligible_user in fresh + on_cooldown:
            try:
                eligible_member = (
                    guild.get_member(eligible_user)
                    or await guild.fetch_member(eligible_user)
                )
                break
            except NotFound:
                # member left / was kicked; other errors (e.g. a Discord outage) abort the
                # tick instead, so the takeover gets retried rather than run with no winner
                continue

        channel = cast(TextChannel, (
            self.bot.get_channel(TAKEOVER_CHANNEL_ID)
            or guild.get_channel(TAKEOVER_CHANNEL_ID)
            or await guild.fetch_channel(TAKEOVER_CHANNEL_ID)
        ))

        # keep the channel's role overwrites, drop member ones (yesterday's winner)
        overwrites = {
            target: overwrite
            for target, overwrite in channel.overwrites.items()
            if _is_role(target)
        }
        everyone = overwrites.get(guild.default_role, PermissionOverwrite())
        everyone.update(send_messages=False)
        overwrites[guild.default_role] = everyone
        if eligible_member is not None:
            overwrites[eligible_member] = PermissionOverwrite(
                send_messages=True,
                create_public_threads=True,
                send_polls=True,
            )

        # always edit, so the channel gets locked even if nobody is eligible
        await channel.edit(overwrites=overwrites)

        if eligible_member is not None:
            await channel.send(f"hello {eligible_member.mention}, you have access to this channel for twenty four (24) hours, enjoy.")
            recent_winners[str(eligible_member.id)] = current_date.timestamp()

        # only start the new day once the takeover went through, so a failure gets retried
        self._write_takeover_data(TakeOverData(
            last_takeover=current_date.timestamp(),
            eligible_users=[],
            recent_winners=recent_winners,
        ))

    @Cog.listener("on_message")
    async def on_message(self, message: Message) -> None:
        if not (
            message.guild is not None
            and message.guild.id == TAKEOVER_GUILD_ID
            and TAKEOVER_CHANNEL_ID not in (
                message.channel.id,
                getattr(message.channel, "parent_id", None),  # threads in the takeover channel
            )
            and not message.author.bot
        ):
            return

        data = self._get_takeover_data()
        if message.author.id in data["eligible_users"]:
            return

        data['eligible_users'].append(message.author.id)
        self._write_takeover_data(data)


    @loop(seconds=30)
    async def looper(self) -> None:
        try:
            await self._check_takeover()
        except Exception:
            log.exception("daily takeover check failed")

    @looper.before_loop
    async def before_looper(self) -> None:
        await self.bot.wait_until_ready()

async def setup(bot: Bot) -> None:
    await bot.add_cog(DailyTakeover(bot))
