"""Weather via Open-Meteo (no API key; fixed hosts)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import Integration, Tool, ToolContext, ToolError, check_response


class ForecastInput(BaseModel):
    location: str = Field(min_length=2, max_length=100, description="City name, e.g. 'Oslo'")
    days: int = Field(3, ge=1, le=7)


def forecast(ctx: ToolContext, a: ForecastInput) -> dict[str, Any]:
    with ctx.client("https://geocoding-api.open-meteo.com") as c:
        geo = check_response(c.get("/v1/search", params={"name": a.location, "count": 1}), "Open-Meteo")
    results = geo.get("results") or []
    if not results:
        raise ToolError(f"Location not found: {a.location}")
    place = results[0]
    with ctx.client("https://api.open-meteo.com") as c:
        data = check_response(
            c.get(
                "/v1/forecast",
                params={
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "forecast_days": a.days,
                    "timezone": "auto",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
                },
            ),
            "Open-Meteo",
        )
    d = data.get("daily", {})
    return {
        "location": f"{place.get('name')}, {place.get('country', '')}".strip(", "),
        "days": [
            {
                "date": d["time"][i],
                "max_c": d["temperature_2m_max"][i],
                "min_c": d["temperature_2m_min"][i],
                "precip_mm": d["precipitation_sum"][i],
                "wind_max_kmh": d["wind_speed_10m_max"][i],
            }
            for i in range(len(d.get("time", [])))
        ],
    }


WEATHER = Integration(
    id="weather",
    name="Weather",
    description="Daily forecasts from Open-Meteo. No account required.",
    tools=[Tool("weather_forecast", "Get a daily weather forecast for a city.", ForecastInput, forecast)],
    docs_url="https://open-meteo.com/",
)
