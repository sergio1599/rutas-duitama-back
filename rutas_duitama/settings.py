"""Backend-only environment configuration."""
from dataclasses import dataclass, field
import os
from pathlib import Path
from urllib.parse import urlsplit

@dataclass(frozen=True)
class Settings:
    ors_api_key: str | None = field(default=None, repr=False)
    api_allowed_origins: tuple[str, ...] = ()
    catalog_directory: Path = Path('data/derived/catalog')

    valhalla_config: Path | None = None
    api_allowed_origin_regex: str | None = r"^https://[a-z0-9-]+--rutas-duitama-front\.amplify\.app$"

    @classmethod
    def from_env(cls) -> 'Settings':
        origins = tuple(s.strip() for s in os.getenv('API_ALLOWED_ORIGINS', '').split(',') if s.strip())
        for origin in origins:
            parsed = urlsplit(origin)
            if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
                raise ValueError('API_ALLOWED_ORIGINS must contain explicit HTTP origins')
        config = os.getenv('VALHALLA_CONFIG', '').strip()
        return cls(os.getenv('ORS_API_KEY', '').strip() or None, origins,
                   Path(os.getenv('CATALOG_DIRECTORY', 'data/derived/catalog')),
                   Path(config) if config else None)
