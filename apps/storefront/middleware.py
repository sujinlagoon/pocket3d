class PublicAssetCacheMiddleware:
    """Apply safe Cache-Control headers for public static assets and cached catalog images."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.method in ("GET", "HEAD") and response.status_code == 200 and not response.has_header("Cache-Control"):
            path = request.path
            if path.startswith("/static/") or path.startswith("/media/cache/") or path.startswith("/media/catalog/") or path.startswith("/media/site/"):
                response["Cache-Control"] = "public, max-age=604800"
        return response
