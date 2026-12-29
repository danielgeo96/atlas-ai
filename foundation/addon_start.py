"""Home Assistant app entrypoint. Read Supervisor options; never print secrets."""
import json
import os
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

UID=10001
PRIORITY=("gemini","groq","openrouter","cloudflare")
TEXT={
    "mobile_notify":"ATLAS_MOBILE_NOTIFY","assist_peer_ip":"ATLAS_ASSIST_PEER_IP",
    "mail_provider":"ATLAS_MAIL_PROVIDER","mail_username":"ATLAS_MAIL_USERNAME","mail_password":"ATLAS_MAIL_PASSWORD",
    "home_alerts_json":"ATLAS_HOME_ALERTS","presence_entity":"ATLAS_PRESENCE_ENTITY","traffic_entity":"ATLAS_TRAFFIC_ENTITY",
    "music_username":"ATLAS_MUSIC_USERNAME","music_playlist":"ATLAS_MUSIC_PLAYLIST","todo_entity":"ATLAS_TODO_ENTITY",
    "atlas_token":"ATLAS_TOKEN","setup_token":"ATLAS_SETUP_TOKEN","music_player":"ATLAS_MUSIC_PLAYER","music_entry_id":"ATLAS_MUSIC_ENTRY_ID","assistant_name":"ATLAS_ASSISTANT_NAME","timezone":"ATLAS_TIMEZONE",
    "gemini_api_key":"GEMINI_API_KEY","gemini_model":"GEMINI_MODEL","groq_api_key":"GROQ_API_KEY","openrouter_api_key":"OPENROUTER_API_KEY",
    "cloudflare_api_key":"CLOUDFLARE_API_KEY","cloudflare_account_id":"CLOUDFLARE_ACCOUNT_ID",
    "azure_speech_key":"AZURE_SPEECH_KEY","azure_speech_region":"AZURE_SPEECH_REGION",
    "calendar_entity":"ATLAS_CALENDAR_ENTITY","searxng_url":"ATLAS_SEARXNG_URL","home_url":"ATLAS_HA_URL","home_token":"ATLAS_HA_TOKEN","home_devices_json":"ATLAS_HA_DEVICES",
    "weather_lat":"ATLAS_WEATHER_LAT","weather_lon":"ATLAS_WEATHER_LON","weather_label":"ATLAS_WEATHER_LABEL",
    "profiles_json":"ATLAS_PROFILES","speaker_entity":"ATLAS_SPEAKER_ENTITY","speaker_media_base":"ATLAS_SPEAKER_MEDIA_BASE","speaker_fetch_ip":"ATLAS_SPEAKER_FETCH_IP",
}
FLAGS={
    "public_briefing_confirmed":"ATLAS_PUBLIC_BRIEFING_CONFIRMED",
    "home_automation_confirmed":"ATLAS_HOME_AUTOMATION_CONFIRMED",
    "gemini_free_only":"GEMINI_FREE_ONLY_CONFIRMED","groq_free_only":"GROQ_FREE_ONLY_CONFIRMED",
    "openrouter_free_only":"OPENROUTER_FREE_ONLY_CONFIRMED","cloudflare_free_only":"CLOUDFLARE_FREE_ONLY_CONFIRMED",
    "azure_f0_confirmed":"AZURE_F0_CONFIRMED","home_enabled":"ATLAS_HA_ENABLED",
    "home_local_http_confirmed":"ATLAS_HA_LOCAL_HTTP_CONFIRMED","home_writes_confirmed":"ATLAS_HA_WRITES_CONFIRMED","home_voice_writes_confirmed":"ATLAS_HA_VOICE_WRITES_CONFIRMED",
    "calendar_writes_confirmed":"ATLAS_CALENDAR_WRITES_CONFIRMED","searxng_local_http_confirmed":"ATLAS_SEARXNG_LOCAL_HTTP_CONFIRMED","wikipedia_enabled":"ATLAS_WIKIPEDIA_ENABLED","speaker_confirmed":"ATLAS_SPEAKER_CONFIRMED",
}

def options_env(data):
    if not isinstance(data,dict) or set(data)-set(TEXT)-set(FLAGS)-{"providers"}:
        raise ValueError("Invalid Atlas app options")
    env={"ATLAS_INGRESS_ONLY":"yes","ATLAS_DB":"/data/atlas/atlas.sqlite3",
         "ATLAS_ASSISTANT_NAME":"אטלס","ATLAS_TIMEZONE":"Asia/Jerusalem",
         "ATLAS_HA_DEVICES":"[]","ATLAS_PROFILES":"[]","ATLAS_HOME_ALERTS":"[]",
         "GEMINI_MODEL":"gemini-4-live","GEMINI_DAILY_LIMIT":"0",
         "GROQ_MODEL":"openai/gpt-oss-120b","OPENROUTER_MODEL":"google/gemma-4-26b-a4b-it:free",
         "CLOUDFLARE_MODEL":"@cf/openai/gpt-oss-20b"}
    for opt,key in TEXT.items():
        if opt in data and data[opt] is not None:
            if not isinstance(data[opt],str) or len(data[opt])>100000:raise ValueError("Invalid text option")
            env[key]=data[opt]
    for opt,key in FLAGS.items():
        value=data.get(opt,False)
        if type(value) is not bool:raise ValueError("Invalid confirmation option")
        env[key]="yes" if value else "no"
    if len(env.get("ATLAS_TOKEN",""))<32:raise ValueError("Configure a private Atlas token of at least 32 characters")
    name=env["ATLAS_ASSISTANT_NAME"]
    if not re.fullmatch(r"[\w\u0590-\u05ff -]{1,30}",name) or not name.strip():raise ValueError("Invalid assistant name")
    ZoneInfo(env["ATLAS_TIMEZONE"])
    from .weather import Weather
    Weather(env.get("ATLAS_WEATHER_LAT"),env.get("ATLAS_WEATHER_LON"),env.get("ATLAS_WEATHER_LABEL",""))
    raw=data.get("providers","")
    if not isinstance(raw,str):raise ValueError("Invalid providers")
    names=[n.strip() for n in raw.split(",") if n.strip()]
    if len(names)!=len(set(names)) or set(names)-set(PRIORITY):raise ValueError("Invalid providers")
    if env["GEMINI_MODEL"] not in ("gemini-4-live","gemini-live-1"):
        raise ValueError("Choose an allowlisted Gemini Live model")
    for n in names:
        if env.get(n.upper()+"_FREE_ONLY_CONFIRMED")!="yes" or not env.get(n.upper()+"_API_KEY"):
            raise ValueError("Every enabled model requires a confirmed free-only account and key")
        if n=="cloudflare" and not env.get("CLOUDFLARE_ACCOUNT_ID"):raise ValueError("Cloudflare account ID required")
    env["ATLAS_LIVE_PROVIDERS"]=",".join(n for n in PRIORITY if n in names)
    for key in ("ATLAS_HA_DEVICES","ATLAS_PROFILES","ATLAS_HOME_ALERTS"):
        if not isinstance(json.loads(env[key]),list):raise ValueError("Invalid JSON list")
    return env

def main():
    try:
        env=options_env(json.loads(Path("/data/options.json").read_text(encoding="utf-8")))
        os.umask(0o077)
        data=Path("/data/atlas")
        data.mkdir(mode=0o700,exist_ok=True)
        if data.is_symlink() or not data.is_dir():raise ValueError("Invalid data directory")
        if os.geteuid()==0:
            os.chown(data,UID,UID)
            os.chmod(data,0o700)
            os.setgroups([]);os.setgid(UID);os.setuid(UID)
        # Only approved variables are passed through, not arbitrary exported secrets.
        launch={"PATH":os.environ.get("PATH","/usr/local/bin:/usr/bin:/bin"),"PYTHONDONTWRITEBYTECODE":"1","LANG":"C.UTF-8",**env}
        os.execve(sys.executable,[sys.executable,"-m","uvicorn","foundation.api:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"],launch)
    except (OSError,ValueError,KeyError,TypeError):
        print("Atlas app startup refused. Review private configuration and permissions.",file=sys.stderr)
        raise SystemExit(1) from None

if __name__=="__main__":main()
