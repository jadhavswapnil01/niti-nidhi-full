# from django.apps import AppConfig


# class CoreConfig(AppConfig):
#     name = 'core'




# core/apps.py

import os
import threading

from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    
    def ready(self):
        # Initialize Twilio service when Django starts
        try:
            from .twilio_service import twilio_service
            print(f"Twilio service initialized: {twilio_service.client is not None}")
        except Exception as e:
            print(f"Failed to initialize Twilio service: {e}")
        if should_warm_up(os.environ):
            threading.Thread(target=_warm_search, name='search-warm-up', daemon=True).start()


def should_warm_up(env):
    """Only the process that answers requests: runserver's child (RUN_MAIN), or any server with SEARCH_WARMUP=1.
    Never tests, the scheduler or other manage.py commands (SEARCH_WARMUP=0 turns it off everywhere)."""
    flag = env.get('SEARCH_WARMUP')
    if flag is not None:
        return flag == '1'
    return env.get('RUN_MAIN') == 'true'


def _warm_search():
    import time
    from django.db import connection
    time.sleep(3)  # let the server finish starting first
    try:
        from .assistant import warm_up
        warm_up()
    finally:
        connection.close()