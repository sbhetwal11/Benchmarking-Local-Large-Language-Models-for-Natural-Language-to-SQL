import os
import httpx
from functools import lru_cache
from jose import jwt, JWTError
from fastapi import HTTPException, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv

load_dotenv()

_bearer = HTTPBearer(auto_error=True)
_KEYCLOAK_URL = os.getenv("KEYCLOAK_URL", "http://localhost:8080")
_REALM = os.getenv("KEYCLOAK_REALM", "pharma-analyst")
_ALGORITHM = os.getenv("JWT_ALGORITHM", "RS256")
_REQUIRED_ROLE = "analyst"


@lru_cache(maxsize=1)
def _get_jwks() -> dict:
    url = f"{_KEYCLOAK_URL}/realms/{_REALM}/protocol/openid-connect/certs"
    try:
        resp = httpx.get(url, timeout=5.0)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Cannot reach Keycloak JWKS: {e}")


def _refresh_jwks() -> dict:
    _get_jwks.cache_clear()
    return _get_jwks()


def verify_token(token: str) -> dict:
    """Validate JWT and return claims. Raises HTTPException on failure."""
    # Try cached JWKS first, refresh on failure
    for attempt in range(2):
        try:
            jwks = _get_jwks() if attempt == 0 else _refresh_jwks()
            claims = jwt.decode(
                token,
                jwks,
                algorithms=[_ALGORITHM],
                options={"verify_aud": False},
            )
            return claims
        except JWTError as e:
            if attempt == 1:
                raise HTTPException(status_code=401, detail=f"Invalid token: {e}")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Token error: {e}")
    raise HTTPException(status_code=401, detail="Token validation failed")


def _extract_roles(claims: dict) -> list[str]:
    roles = []
    # Keycloak puts roles in realm_access.roles
    realm_access = claims.get("realm_access", {})
    roles.extend(realm_access.get("roles", []))
    # Also check resource_access
    resource_access = claims.get("resource_access", {})
    for resource in resource_access.values():
        roles.extend(resource.get("roles", []))
    return roles


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(_bearer),
) -> dict:
    """FastAPI dependency: validates token and enforces analyst role."""
    claims = verify_token(credentials.credentials)

    roles = _extract_roles(claims)
    if _REQUIRED_ROLE not in roles:
        raise HTTPException(
            status_code=403,
            detail=f"Access denied: '{_REQUIRED_ROLE}' role required",
        )

    return {
        "username": claims.get("preferred_username", claims.get("sub", "unknown")),
        "email": claims.get("email", ""),
        "roles": roles,
        "token": credentials.credentials,
    }


def check_keycloak_health() -> bool:
    try:
        url = f"{_KEYCLOAK_URL}/realms/{_REALM}/.well-known/openid-configuration"
        resp = httpx.get(url, timeout=3.0)
        return resp.status_code == 200
    except Exception:
        return False
