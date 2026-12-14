"""
check_keys.py - one cheap call per service to confirm each key in bizscraper/.env works.
Never prints key values. Account/balance endpoints are used where they exist (free);
otherwise a single minimal search/lookup.

Usage: python check_keys.py
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from keys import key

T = 20
CAIRO = (30.0444, 31.2357)


def serper():
    r = requests.post("https://google.serper.dev/search", timeout=T,
                      headers={"X-API-KEY": key("SERPER_API_KEY"), "Content-Type": "application/json"},
                      json={"q": "site:linkedin.com/company dental clinic Cairo", "num": 1})
    return r.status_code == 200, f"HTTP {r.status_code}, {len(r.json().get('organic', [])) if r.ok else r.text[:80]} result(s) - used 1 search credit"


def exa():
    r = requests.post("https://api.exa.ai/search", timeout=T,
                      headers={"x-api-key": key("EXA_API_KEY"), "Content-Type": "application/json"},
                      json={"query": "dental clinic Cairo linkedin", "numResults": 1})
    return r.ok, f"HTTP {r.status_code}, {len(r.json().get('results', [])) if r.ok else r.text[:80]} result(s) - tiny credit use"


def jina():
    r = requests.get("https://s.jina.ai/", timeout=40,
                     headers={"Authorization": f"Bearer {key('JINA_API_KEY')}", "Accept": "application/json",
                              "X-Respond-With": "no-content"},
                     params={"q": "dental clinic Cairo linkedin"})
    return r.ok, f"HTTP {r.status_code}, {len(r.json().get('data', [])) if r.ok else r.text[:80]} result(s) - small token use"


def geoapify():
    r = requests.get("https://api.geoapify.com/v2/places", timeout=T, params={
        "categories": "catering.restaurant", "filter": f"circle:{CAIRO[1]},{CAIRO[0]},500",
        "limit": 1, "apiKey": key("GEOAPIFY_API_KEY")})
    return r.ok, f"HTTP {r.status_code}, {len(r.json().get('features', [])) if r.ok else r.text[:80]} place(s)"


def foursquare():
    k = key("FOURSQUARE_API_KEY")
    # new Places API (service keys), then legacy v3
    r = requests.get("https://places-api.foursquare.com/places/search", timeout=T,
                     headers={"Authorization": f"Bearer {k}", "X-Places-Api-Version": "2025-06-17",
                              "Accept": "application/json"},
                     params={"ll": f"{CAIRO[0]},{CAIRO[1]}", "limit": 1})
    if r.ok:
        return True, f"HTTP 200 (new Places API), {len(r.json().get('results', []))} place(s)"
    r2 = requests.get("https://api.foursquare.com/v3/places/search", timeout=T,
                      headers={"Authorization": k, "Accept": "application/json"},
                      params={"ll": f"{CAIRO[0]},{CAIRO[1]}", "limit": 1})
    if r2.ok:
        return True, f"HTTP 200 (v3 API), {len(r2.json().get('results', []))} place(s)"
    return False, f"new API HTTP {r.status_code}: {r.text[:70]} | v3 HTTP {r2.status_code}: {r2.text[:70]}"


def getprospect():
    # v2 API (v1 was removed): free balance call, auth via x-api-key header
    r = requests.get("https://api.getprospect.com/v2/credits", timeout=T,
                     headers={"x-api-key": key("GETPROSPECT_API_KEY"), "Content-Type": "application/json"})
    if not r.ok:
        return False, f"HTTP {r.status_code}: {r.text[:90]}"
    data = r.json().get("data", {})
    bal = ", ".join(f"{t} {v.get('available')}" for t, v in data.items() if isinstance(v, dict))
    return True, f"credits: {bal}"


def emailable():
    r = requests.get("https://api.emailable.com/v1/account", timeout=T, params={"api_key": key("EMAILABLE_API_KEY")})
    if r.ok:
        j = r.json()
        return True, f"HTTP 200, credits available: {j.get('available_credits')}"
    return False, f"HTTP {r.status_code}: {r.text[:80]}"


def hunter():
    r = requests.get("https://api.hunter.io/v2/account", timeout=T, params={"api_key": key("HUNTER_API_KEY")})
    if r.ok:
        req = r.json()["data"].get("requests", {})
        s, v = req.get("searches", {}), req.get("verifications", {})
        return True, f"searches {s.get('used')}/{s.get('available')}, verifications {v.get('used')}/{v.get('available')}"
    return False, f"HTTP {r.status_code}: {r.text[:80]}"


def snov():
    t = requests.post("https://api.snov.io/v1/oauth/access_token", timeout=T, json={
        "grant_type": "client_credentials", "client_id": key("SNOV_CLIENT_ID"),
        "client_secret": key("SNOV_CLIENT_SECRET")})
    if not t.ok:
        return False, f"token HTTP {t.status_code}"
    r = requests.get("https://api.snov.io/v1/get-balance", timeout=T,
                     headers={"Authorization": f"Bearer {t.json()['access_token']}"})
    return r.ok, f"balance: {r.json().get('data', {}).get('balance') if r.ok else r.text[:80]}"


def prospeo():
    r = requests.post("https://api.prospeo.io/account-information", timeout=T,
                      headers={"X-KEY": key("PROSPEO_API_KEY"), "Content-Type": "application/json"})
    if r.ok:
        resp = r.json().get("response", {})
        return True, f"remaining credits: {resp.get('remaining_credits')}"
    return False, f"HTTP {r.status_code}: {r.text[:80]}"


CHECKS = [
    ("Serper (search)", ("SERPER_API_KEY",), serper),
    ("Exa (search fallback)", ("EXA_API_KEY",), exa),
    ("Jina (search fallback)", ("JINA_API_KEY",), jina),
    ("Geoapify (places)", ("GEOAPIFY_API_KEY",), geoapify),
    ("Foursquare (places)", ("FOURSQUARE_API_KEY",), foursquare),
    ("GetProspect (email finder)", ("GETPROSPECT_API_KEY",), getprospect),
    ("Emailable (verifier)", ("EMAILABLE_API_KEY",), emailable),
    ("Hunter (email finder)", ("HUNTER_API_KEY",), hunter),
    ("Snov (email finder)", ("SNOV_CLIENT_ID", "SNOV_CLIENT_SECRET"), snov),
    ("Prospeo (email finder)", ("PROSPEO_API_KEY",), prospeo),
]
MISSING_ONLY = ["GOOGLE_CSE_KEY", "BRAVE_API_KEY", "TOMTOM_API_KEY",
                "GOOGLE_PLACES_API_KEY", "TOMBA_API_KEY", "SKRAPP_API_KEY",
                "VOILANORBERT_API_KEY", "ZEROBOUNCE_API_KEY", "CLEAROUT_API_KEY"]

if __name__ == "__main__":
    for label, names, fn in CHECKS:
        if not all(key(n) for n in names):
            print(f"[ -- ] {label:28} no key")
            continue
        try:
            ok, msg = fn()
        except Exception as e:
            ok, msg = False, f"{type(e).__name__}: {str(e)[:80]}"
        print(f"[{' OK ' if ok else 'FAIL'}] {label:28} {msg}")
    print("not set yet:", ", ".join(n for n in MISSING_ONLY if not key(n)))
