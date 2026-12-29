from django.apps import AppConfig


class TradeConfig(AppConfig):
    name = 'gravewright.trade'
    label = 'gravewright_trade'
    verbose_name = 'Trade'

    def ready(self):
        from . import signals  # noqa: F401
