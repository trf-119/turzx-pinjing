"""Tempo via Open-Meteo (gratuito, sem chave). Atualiza a cada 15 minutos."""
import json
import ssl
import threading
import time
import urllib.parse
import urllib.request

import certifi

CODES = {0: ("晴朗", "sun"), 1: ("少云", "sun_cloud"), 2: ("局部多云", "sun_cloud"),
         3: ("阴天", "cloud"), 45: ("雾", "fog"), 48: ("雾凇", "fog"),
         51: ("小毛毛雨", "rain"), 53: ("毛毛雨", "rain"), 55: ("强毛毛雨", "rain"),
         61: ("小雨", "rain"), 63: ("中雨", "rain"), 65: ("大雨", "rain"),
         71: ("小雪", "snow"), 73: ("中雪", "snow"), 75: ("大雪", "snow"),
         80: ("小阵雨", "rain"), 81: ("中阵雨", "rain"), 82: ("强阵雨", "rain"),
         95: ("雷暴", "storm"), 96: ("雷暴伴小冰雹", "storm"), 99: ("雷暴伴大冰雹", "storm")}
REFRESH = 15 * 60


_SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def _get(url, params):
    request = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}")
    with urllib.request.urlopen(request, timeout=10, context=_SSL_CONTEXT) as response:
        return json.load(response)


class Weather:
    def __init__(self, city):
        self.city = city
        self.values = {}
        self.forecast = []  # [{day, max, min, icon}]
        self._wake = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def set_city(self, city):
        if city != self.city:
            self.city = city
            self._wake.set()

    def _loop(self):
        while True:
            try:
                self._fetch()
                wait = REFRESH
            except Exception as e:
                print("天气：", e)
                wait = 60
            self._wake.wait(wait)
            self._wake.clear()

    def _fetch(self):
        place = _get("https://geocoding-api.open-meteo.com/v1/search",
                     {"name": self.city, "count": 1, "language": "zh"})["results"][0]
        d = _get("https://api.open-meteo.com/v1/forecast", {
            "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,wind_direction_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset,uv_index_max",
            "forecast_days": 5})
        cur, day = d["current"], d["daily"]
        desc, icon = CODES.get(cur["weather_code"], ("—", "cloud"))
        self.values = {
            "weather_city": place["name"], "weather_temp": round(cur["temperature_2m"]),
            "weather_feels": round(cur["apparent_temperature"]), "weather_hum": cur["relative_humidity_2m"],
            "weather_wind": round(cur["wind_speed_10m"]), "weather_desc": desc, "weather_icon": icon,
            "weather_max": round(day["temperature_2m_max"][0]), "weather_min": round(day["temperature_2m_min"][0]),
            "weather_rain": day["precipitation_probability_max"][0] or 0,
            "weather_sunrise": str(day.get("sunrise", [""])[0]).split("T")[-1][:5],
            "weather_sunset": str(day.get("sunset", [""])[0]).split("T")[-1][:5],
            "weather_wind_dir": round(cur.get("wind_direction_10m") or 0),
            "weather_uv": round(day.get("uv_index_max", [0])[0] or 0, 1),
        }
        from sensors import DAYS
        self.forecast = []
        for i, date in enumerate(day["time"]):
            wd = time.strptime(date, "%Y-%m-%d").tm_wday
            self.forecast.append({"day": "今天" if i == 0 else DAYS[wd][:3],
                                  "max": round(day["temperature_2m_max"][i]),
                                  "min": round(day["temperature_2m_min"][i]),
                                  "icon": CODES.get(day["weather_code"][i], ("", "cloud"))[1]})
