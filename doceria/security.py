"""Cabeçalhos de segurança, política de conteúdo (CSP), robots.txt e proteção contra cache de páginas privadas."""
import secrets

from flask import Response, current_app, g

CSP_TEMPLATE = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'nonce-{nonce}'",           # só o nosso JavaScript (scripts embutidos precisam do nonce)
    "style-src 'self' https://fonts.googleapis.com",
    "font-src https://fonts.gstatic.com",
    "img-src 'self' data:",
    "connect-src 'self'",
    "form-action 'self'",                          # formulários só enviam para o próprio site
    "frame-ancestors 'none'",                      # ninguém pode embutir o site num iframe (clickjacking)
    "base-uri 'none'",
    "object-src 'none'",
])


def init_app(app):
    @app.before_request
    def make_nonce():
        g.csp_nonce = secrets.token_urlsafe(16)

    app.jinja_env.globals["csp_nonce"] = lambda: g.get("csp_nonce", "")

    @app.after_request
    def security_headers(resp):
        h = resp.headers
        h["Content-Security-Policy"] = CSP_TEMPLATE.format(nonce=g.get("csp_nonce", ""))
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["X-Robots-Tag"] = "noindex, nofollow, noarchive"   # sistema privado: fora dos buscadores
        if current_app.config.get("SESSION_COOKIE_SECURE"):
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if not resp.direct_passthrough and "Cache-Control" not in h:
            # páginas com dados não ficam guardadas no navegador (nem aparecem no botão "voltar" depois de sair)
            h["Cache-Control"] = "no-store"
            h["Pragma"] = "no-cache"
        return resp

    @app.route("/robots.txt")
    def robots():
        return Response("User-agent: *\nDisallow: /\n", mimetype="text/plain")
