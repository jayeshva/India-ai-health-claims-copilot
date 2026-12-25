"""Use cases behind the HTTP routes. Routers in app/api only read the request, check access and shape the response;
the work is done here (or in pipeline/, rules/, policies/, assistant/), so a worker, a CLI or a test can call it
directly. Services raise ServiceError subclasses, which main.py turns into HTTP errors."""
