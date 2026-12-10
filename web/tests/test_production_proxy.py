from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, override_settings

from web.middleware import LimiteSolicitudesMiddleware


@override_settings(SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
def test_logins_from_different_visitors_do_not_share_proxy_limit():
    cache.clear()
    factory = RequestFactory()
    middleware = LimiteSolicitudesMiddleware(lambda request: HttpResponse())
    for ip in ("192.0.2.10", "192.0.2.11"):
        for _ in range(5):
            request = factory.post("/acceso/ingresar/", REMOTE_ADDR="172.18.0.2", HTTP_X_VITADENT_CLIENT_IP=ip)
            assert middleware(request).status_code == 200
        request = factory.post("/acceso/ingresar/", REMOTE_ADDR="172.18.0.2", HTTP_X_VITADENT_CLIENT_IP=ip)
        assert middleware(request).status_code == 429
    cache.clear()


@override_settings(SECURE_PROXY_SSL_HEADER=None)
def test_untrusted_header_cannot_bypass_login_limit():
    cache.clear()
    factory = RequestFactory()
    middleware = LimiteSolicitudesMiddleware(lambda request: HttpResponse())
    for i in range(6):
        request = factory.post("/acceso/ingresar/", REMOTE_ADDR="192.0.2.20", HTTP_X_VITADENT_CLIENT_IP=f"192.0.2.{i + 30}")
        assert middleware(request).status_code == (200 if i < 5 else 429)
    cache.clear()
