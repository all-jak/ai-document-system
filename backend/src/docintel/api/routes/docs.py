"""The page on which the API can be read and tried out."""

from __future__ import annotations

import base64
import hashlib

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

_VIEWER = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0"
# A browser only runs these files if they are the ones this page was made with.
_SCRIPT = "sha384-fUpRgC19yPykTqzdrUbdAg8NTiu16NEKf9U12J+IJWCg8/1mEI8f2+PEIz60Wyd+"
_STYLE = "sha384-z/AtSaOHGn5MJ5auAHXUypohywlIWLBZo1jeGmhdpVIbCnFhxAH92cwdV41oyINc"
_START = """
SwaggerUIBundle({
  url: "/openapi.json",
  dom_id: "#api",
  deepLinking: true,
  presets: [SwaggerUIBundle.presets.apis],
});
"""
_START_HASH = base64.b64encode(hashlib.sha256(_START.encode()).digest()).decode()
_PAGE = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Doc System API</title>
<link rel="stylesheet" href="{_VIEWER}/swagger-ui.css" integrity="{_STYLE}" crossorigin="anonymous">
</head>
<body>
<div id="api"></div>
<script src="{_VIEWER}/swagger-ui-bundle.js" integrity="{_SCRIPT}" crossorigin="anonymous"></script>
<script>{_START}</script>
</body>
</html>
"""
_POLICY = (
    "default-src 'none'; connect-src 'self'; img-src data:; "
    f"script-src {_VIEWER}/swagger-ui-bundle.js 'sha256-{_START_HASH}'; "
    f"style-src {_VIEWER}/swagger-ui.css 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


@router.get("/docs", include_in_schema=False)
def read_docs() -> HTMLResponse:
    return HTMLResponse(_PAGE, headers={"Content-Security-Policy": _POLICY})
