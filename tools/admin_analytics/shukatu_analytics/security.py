import argparse
import ctypes
import json
import logging
import os
import re
from pathlib import Path
from ctypes import wintypes

from .model import SafeError

REPO = Path(__file__).resolve().parents[3]
SCOPES = (
    "https://www.googleapis.com/auth/admob.report",
    "https://www.googleapis.com/auth/analytics.readonly",
)


def quiet_auth_logging():
    # Library DEBUG/INFO logs can contain callback URLs or OAuth payloads.
    for name in ("google_auth_oauthlib", "google.auth", "requests_oauthlib", "oauthlib", "urllib3"):
        logging.getLogger(name).setLevel(logging.CRITICAL)


def outside_repo(path: Path) -> Path:
    path = path.expanduser().resolve()
    if path == REPO or REPO in path.parents:
        raise SafeError("configuration", "認証・保存先はリポジトリの外を指定してください")
    return path


def data_dir() -> Path:
    if os.name != "nt":
        raise SafeError("unsupported", "この認証ストアはWindows専用です")
    root = outside_repo(Path(os.environ.get("LOCALAPPDATA", "~")) / "MyShukatuAnalytics")
    root.mkdir(parents=True, exist_ok=True)
    return root


class Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(value: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        raise SafeError("unsupported", "Windows DPAPIが必要です")
    buffer = ctypes.create_string_buffer(value)
    incoming = Blob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    outgoing = Blob()
    crypt = ctypes.windll.crypt32
    if decrypt:
        success = crypt.CryptUnprotectData(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing))
    else:
        success = crypt.CryptProtectData(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing))
    if not success:
        raise SafeError("authentication", "認証ストアを復号・保存できません。同じWindowsユーザーで再認証してください")
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(outgoing.pbData)


class TokenStore:
    def __init__(self, path: Path | None = None):
        self.path = outside_repo(path or data_dir() / "oauth.dpapi")

    def write(self, value: dict):
        encrypted = dpapi(json.dumps(value).encode())
        temporary = self.path.with_suffix(".tmp")
        temporary.write_bytes(encrypted)
        os.replace(temporary, self.path)

    def read(self):
        try:
            value = json.loads(dpapi(self.path.read_bytes(), decrypt=True))
            if set(value.get("scopes", [])) != set(SCOPES):
                raise ValueError()
            if value.get("token_uri") != "https://oauth2.googleapis.com/token":
                raise ValueError()
            return value
        except (ValueError, OSError):
            raise SafeError("authentication", "認証が必要です。authコマンドを実行してください") from None


def authorized_session(store=None):
    quiet_auth_logging()
    from google.auth.transport.requests import AuthorizedSession, Request
    from google.oauth2.credentials import Credentials

    store = store or TokenStore()
    try:
        credentials = Credentials.from_authorized_user_info(store.read(), scopes=SCOPES)
        if not credentials.valid:
            credentials.refresh(Request())
            store.write(json.loads(credentials.to_json()))
        return AuthorizedSession(credentials)
    except SafeError:
        raise
    except Exception:
        raise SafeError(
            "authentication", "OAuth更新に失敗しました。ネットワークと認証の期限を確認してください"
        ) from None


def load_config(path: Path | None = None):
    try:
        config = json.loads(outside_repo(path or data_dir() / "analytics.local.json").read_text(encoding="utf-8-sig"))
        assert re.fullmatch(r"pub-\d+", config["publisher_id"])
        assert re.fullmatch(r"\d+", config["property_id"])
        assert re.fullmatch(r"[A-Z]{3}", config["currency"])
        assert config["targets"]
        from zoneinfo import ZoneInfo

        for key in ("expected_admob_timezone", "expected_ga4_timezone"):
            ZoneInfo(config[key])
        for target in config["targets"]:
            assert target["platform"] in ("Android", "iOS")
            assert re.fullmatch(r"\d+", target["stream_id"])
            assert re.fullmatch(r"ca-app-pub-\d+~\d+", target["admob_app_id"])
            assert target["admob_app_id"].startswith("ca-app-" + config["publisher_id"] + "~")
        assert len({t["stream_id"] for t in config["targets"]}) == len(config["targets"])
        assert isinstance(config["production_data_verified"], bool)
        assert isinstance(config["ga4_revenue_link_verified"], bool)
        return config
    except SafeError:
        raise
    except Exception:
        raise SafeError("configuration", "外部設定が未作成または不正です。READMEの設定手順を確認してください") from None


def main():
    quiet_auth_logging()
    parser = argparse.ArgumentParser(description="Windows用 読み取り専用OAuth認証")
    parser.add_argument("client_secret", type=Path)
    args = parser.parse_args()
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow

        secret = outside_repo(args.client_secret)
        client = json.loads(secret.read_text(encoding="utf-8-sig"))["installed"]
        if (
            client["auth_uri"] != "https://accounts.google.com/o/oauth2/auth"
            or client["token_uri"] != "https://oauth2.googleapis.com/token"
        ):
            raise SafeError("configuration", "GoogleのデスクトップOAuthクライアントを指定してください")
        flow = InstalledAppFlow.from_client_config(
            {"installed": client}, scopes=SCOPES, autogenerate_code_verifier=True
        )
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            authorization_prompt_message="ブラウザーで読み取り専用アクセスを確認してください。",
            success_message="認証が完了しました。このタブを閉じてください。",
            access_type="offline",
            prompt="consent",
        )
        TokenStore().write(json.loads(credentials.to_json()))
        print("認証情報をWindowsユーザー専用のDPAPIストアに保存しました。")
    except Exception:
        print(
            "認証できませんでした。クライアントの種類・保存先・ブラウザーの許可を確認してください。秘密情報は出力しません。"
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
