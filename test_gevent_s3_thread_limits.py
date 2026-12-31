"""Unit tests for gevent/S3 native-thread limits (no database, no live S3)."""

from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch


def _load_gunicorn_conf():
    path = Path(__file__).resolve().parent / 'gunicorn.conf.py'
    spec = importlib.util.spec_from_file_location('gunicorn_conf_under_test', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


gunicorn_conf = _load_gunicorn_conf()


class TestConfigureGeventNativeThreadLimits(unittest.TestCase):
    def test_sets_stack_size_and_hub_pool_from_args(self):
        from gevent.hub import Hub

        previous_pool = Hub.threadpool_size
        try:
            with patch('_thread.stack_size') as stack_size:
                stack, pool = gunicorn_conf.configure_gevent_native_thread_limits(
                    stack_size=2 * 1024 * 1024,
                    threadpool_size=3,
                )
            stack_size.assert_called_once_with(2 * 1024 * 1024)
            self.assertEqual(stack, 2 * 1024 * 1024)
            self.assertEqual(pool, 3)
            self.assertEqual(Hub.threadpool_size, 3)
        finally:
            Hub.threadpool_size = previous_pool

    def test_reads_env_defaults(self):
        from gevent.hub import Hub

        previous_pool = Hub.threadpool_size
        env = {
            'GEVENT_THREAD_STACK_SIZE': '2097152',
            'GEVENT_THREADPOOL_SIZE': '5',
        }
        try:
            with patch.dict(os.environ, env, clear=False), patch(
                '_thread.stack_size'
            ) as stack_size:
                stack, pool = gunicorn_conf.configure_gevent_native_thread_limits()
            stack_size.assert_called_once_with(2097152)
            self.assertEqual((stack, pool), (2097152, 5))
            self.assertEqual(Hub.threadpool_size, 5)
        finally:
            Hub.threadpool_size = previous_pool

    def test_invalid_env_falls_back_to_defaults(self):
        from gevent.hub import Hub

        previous_pool = Hub.threadpool_size
        env = {
            'GEVENT_THREAD_STACK_SIZE': 'not-an-int',
            'GEVENT_THREADPOOL_SIZE': 'also-bad',
        }
        try:
            with patch.dict(os.environ, env, clear=False), patch(
                '_thread.stack_size'
            ) as stack_size:
                stack, pool = gunicorn_conf.configure_gevent_native_thread_limits()
            stack_size.assert_called_once_with(1048576)
            self.assertEqual((stack, pool), (1048576, 4))
            self.assertEqual(Hub.threadpool_size, 4)
        finally:
            Hub.threadpool_size = previous_pool


class TestGunicornBind(unittest.TestCase):
    def test_prefers_railway_port(self):
        env = {'PORT': '8080', 'GUNICORN_BIND': '0.0.0.0:8069'}
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(gunicorn_conf._gunicorn_bind(), '0.0.0.0:8080')

    def test_falls_back_to_gunicorn_bind(self):
        env = {'GUNICORN_BIND': '0.0.0.0:8069'}
        with patch.dict(os.environ, env, clear=False):
            os.environ.pop('PORT', None)
            self.assertEqual(gunicorn_conf._gunicorn_bind(), '0.0.0.0:8069')


class TestForceAiohttpAsyncResolver(unittest.TestCase):
    def test_default_resolver_is_async(self):
        import aiohttp.resolver as aiohttp_resolver

        previous = aiohttp_resolver.DefaultResolver
        try:
            chosen = gunicorn_conf.force_aiohttp_async_resolver()
            self.assertIs(chosen, aiohttp_resolver.AsyncResolver)
            self.assertIs(
                aiohttp_resolver.DefaultResolver, aiohttp_resolver.AsyncResolver
            )
        finally:
            aiohttp_resolver.DefaultResolver = previous


if __name__ == '__main__':
    unittest.main()
