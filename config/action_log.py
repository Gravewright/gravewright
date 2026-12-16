"""Opt-in HTTP diagnostics without URLs, query strings, bodies or credentials."""

from asgiref.sync import iscoroutinefunction, markcoroutinefunction, sync_to_async

from gravewright.administration.configuration import runtime
from gravewright.realtime import metrics


class ActionLogMiddleware:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        self.async_mode = iscoroutinefunction(get_response)
        if self.async_mode:
            markcoroutinefunction(self)

    def __call__(self, request):
        if self.async_mode:
            return self.__acall__(request)
        if not runtime.GRAVEWRIGHT_ACTION_LOG_ENABLED:
            return self.get_response(request)
        with metrics.handler('http') as measured:
            metrics.identity(user_id=getattr(request.user, 'pk', None))
            self.describe(request, measured)
            response = self.get_response(request)
            self.finish(response, measured)
            return response

    async def __acall__(self, request):
        # Keep the ASGI chain asynchronous even with diagnostics disabled.
        # A disconnected client must cancel the awaiting task directly, without
        # an extra AsyncToSync/SyncToAsync round trip for the entire request.
        if not runtime.GRAVEWRIGHT_ACTION_LOG_ENABLED:
            return await self.get_response(request)
        with metrics.handler('http') as measured:
            if hasattr(request, 'auser'):
                user = await request.auser()
                user_id = getattr(user, 'pk', None)
            else:
                user_id = await sync_to_async(
                    lambda: getattr(getattr(request, 'user', None), 'pk', None),
                    thread_sensitive=True,
                )()
            metrics.identity(user_id=user_id)
            self.describe(request, measured)
            response = await self.get_response(request)
            self.finish(response, measured)
            return response

    @staticmethod
    def describe(request, measured):
        measured.details['method'] = request.method if request.method in {
            'GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'} else 'unknown'

    @staticmethod
    def finish(response, measured):
        measured.details['status'] = response.status_code
        measured.outcome = 'failed' if response.status_code >= 500 else (
            'rejected' if response.status_code >= 400 else 'completed')

    def process_view(self, request, view, args, kwargs):
        # Resolver-owned names identify the endpoint even when decorators hide
        # the domain service from SQLite's stack. Never log captured URL values.
        if metrics.detailed() is not None:
            metrics.label(request.resolver_match.view_name)
            metrics.identity(table_id=kwargs.get('campaign_id'), scene_id=kwargs.get('scene_id'))
