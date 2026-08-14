"""Azure OpenAI adapter using the same Azure CLI authentication as the workspace sample."""

import json
import os
import subprocess
import time

from openai import AzureOpenAI

API_VERSION = "2024-12-01-preview"
SCOPE = "https://cognitiveservices.azure.com/.default"


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"set {name} before making an Azure model request")
    return value


def deployment() -> str:
    return required("AZURE_OPENAI_DEPLOYMENT")


def token_provider(scope: str):
    resource = scope.removesuffix("/.default")
    cache = {"token": "", "expires": 0}

    def get_token() -> str:
        now = int(time.time())
        if cache["token"] and cache["expires"] - now > 300:
            return cache["token"]
        raw = subprocess.check_output(
            ["az", "account", "get-access-token", "--resource", resource, "-o", "json"],
            text=True,
        )
        payload = json.loads(raw)
        cache["token"] = payload["accessToken"]
        cache["expires"] = int(payload.get("expires_on") or now + 3000)
        return cache["token"]

    return get_token


def create_client() -> AzureOpenAI:
    return AzureOpenAI(
        azure_endpoint=required("AZURE_OPENAI_ENDPOINT"),
        api_version=API_VERSION,
        azure_ad_token_provider=token_provider(SCOPE),
    )
