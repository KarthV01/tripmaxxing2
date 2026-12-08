import os

from services.http import ProviderError, json_request


def key():
    return os.getenv("SERPER_API_KEY")


async def request(client, endpoint, query, country=None):
    if not (api_key := key()):
        raise ProviderError("Serper")
    body = {"q": query, "num": 12, "hl": "en"}
    if country:
        body["gl"] = country.lower()
    return await json_request(client, "Serper", "POST", f"https://google.serper.dev/{endpoint}",
                              headers={"X-API-KEY": api_key}, json=body)


async def get_restaurants(client, destination, dietary, cuisines, country=None):
    terms = " ".join([*dietary, *cuisines, "restaurants", "in", destination])
    return (await request(client, "places", terms, country)).get("places", [])


async def get_events(client, destination, start, end, country=None):
    return await request(client, "search", f"events in {destination} {start} through {end} exact date and time tickets", country)


async def get_activity_prices(client, name, destination, country=None):
    return await request(client, "search", f"{name} {destination} official regular adult admission price", country)
