from datetime import date

from pydantic import ValidationError

from planning_models import DailyForecast
from services.http import cached, json_request, remember

FIELDS = ("temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "wind_gusts_10m_max", "weather_code")


async def get_forecast(client, point, dates):
    cache_key = ("weather", point)
    forecasts = cached(cache_key)
    if forecasts is None:
        data = await json_request(client, "Open-Meteo", "GET", "https://api.open-meteo.com/v1/forecast", params={
            "latitude": point.lat, "longitude": point.lng, "timezone": "auto",
            "daily": ",".join(FIELDS), "forecast_days": 16,
        })
        daily = data.get("daily", {})
        forecasts = {}
        for values in zip(daily.get("time", []), *(daily.get(field, []) for field in FIELDS)):
            day, high, low, rain, gust, code = values
            try:
                forecasts[date.fromisoformat(day)] = DailyForecast(
                    highC=high, lowC=low, precipitationPct=rain, gustKph=gust, weatherCode=code,
                )
            except (ValueError, TypeError, ValidationError):
                continue
        remember(cache_key, forecasts, 600)
    return {day: forecasts[day] for day in dates if day in forecasts}


def adverse(forecast):
    return forecast and (forecast.precipitationPct >= 60 or forecast.highC <= 0 or
                         forecast.highC >= 35 or forecast.gustKph >= 50)


def clothing(forecast):
    notes = []
    if (forecast.lowC if forecast.lowC is not None else forecast.highC) <= 8:
        notes.append("Pack a warm layer.")
    if forecast.highC >= 26:
        notes.append("Wear light clothing during the warmest hours.")
    if forecast.precipitationPct >= 40:
        notes.append("Bring a rain jacket or umbrella.")
    if forecast.gustKph >= 45:
        notes.append("Bring a wind-resistant layer.")
    return " ".join(notes) or "Wear comfortable walking shoes and bring a light layer."
