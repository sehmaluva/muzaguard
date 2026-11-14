import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.core.models import Profile
from apps.core.permissions import has_minimum_role
from apps.sensors.realtime import SENSOR_READINGS_GROUP


@database_sync_to_async
def user_from_access_token(token):
    if not token:
        return None
    try:
        access = AccessToken(token)
    except TokenError:
        return None
    user = get_user_model().objects.filter(pk=access.get("user_id")).first()
    if user is None or not user.is_active:
        return None
    if not has_minimum_role(user, Profile.ROLE_VIEWER):
        return None
    return user


class ReadingConsumer(AsyncWebsocketConsumer):
    """Dashboard clients receive each reading as soon as ingest stores it."""

    async def connect(self):
        query = self.scope.get("query_string", b"").decode()
        token = ""
        for part in query.split("&"):
            if part.startswith("token="):
                from urllib.parse import unquote

                token = unquote(part.split("=", 1)[1])
                break
        user = await user_from_access_token(token)
        if user is None:
            await self.close(code=4401)
            return
        self.joined = False
        await self.channel_layer.group_add(SENSOR_READINGS_GROUP, self.channel_name)
        self.joined = True
        await self.accept()

    async def disconnect(self, code):
        if getattr(self, "joined", False):
            await self.channel_layer.group_discard(SENSOR_READINGS_GROUP, self.channel_name)

    async def reading_created(self, event):
        await self.send(
            text_data=json.dumps({"type": "reading", "reading": event["reading"]})
        )
