"""Root entry point so Render's default `gunicorn app:app` works.
The real application lives in backend/app.py."""
import os, sys, importlib.util
_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend", "app.py")
_spec = importlib.util.spec_from_file_location("backend_app", _p)
_m = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_m)
app = _m.app
