"""Download real public datasets across industries. No synthesis -- whatever arrives, arrives."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

# (filename, industry, url) -- public, well-known, directly downloadable.
SOURCES: list[tuple[str, str, str]] = [
    (
        "titanic.csv",
        "transport/insurance",
        "https://raw.githubusercontent.com/datasciencedojo/datasets/master/titanic.csv",
    ),
    (
        "iris.csv",
        "research",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/iris.csv",
    ),
    (
        "tips.csv",
        "retail",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/tips.csv",
    ),
    (
        "planets.csv",
        "research",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/planets.csv",
    ),
    (
        "diamonds.csv",
        "retail",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/diamonds.csv",
    ),
    (
        "penguins.csv",
        "research",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/penguins.csv",
    ),
    (
        "flights.csv",
        "transport",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/flights.csv",
    ),
    (
        "car_crashes.csv",
        "insurance",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/car_crashes.csv",
    ),
    (
        "healthexp.csv",
        "healthcare",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/healthexp.csv",
    ),
    (
        "taxis.csv",
        "transport",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/taxis.csv",
    ),
    (
        "mpg.csv",
        "manufacturing",
        "https://raw.githubusercontent.com/mwaskom/seaborn-data/master/mpg.csv",
    ),
    (
        "gapminder.csv",
        "government",
        "https://raw.githubusercontent.com/plotly/datasets/master/gapminder_with_codes.csv",
    ),
    (
        "2014_usa_states.csv",
        "government",
        "https://raw.githubusercontent.com/plotly/datasets/master/2014_usa_states.csv",
    ),
    (
        "wind_speed.csv",
        "energy",
        "https://raw.githubusercontent.com/plotly/datasets/master/wind_speed_laurel_nebraska.csv",
    ),
    (
        "school_earnings.csv",
        "education",
        "https://raw.githubusercontent.com/plotly/datasets/master/school_earnings.csv",
    ),
    (
        "finance_charts.csv",
        "finance",
        "https://raw.githubusercontent.com/plotly/datasets/master/finance-charts-apple.csv",
    ),
    (
        "us_ag_exports.csv",
        "agriculture",
        "https://raw.githubusercontent.com/plotly/datasets/master/2011_us_ag_exports.csv",
    ),
    (
        "world_bank.csv",
        "finance",
        "https://raw.githubusercontent.com/plotly/datasets/master/2014_world_gdp_with_codes.csv",
    ),
    (
        "volcano.csv",
        "research",
        "https://raw.githubusercontent.com/plotly/datasets/master/volcano.csv",
    ),
    (
        "earthquakes.csv",
        "government",
        "https://raw.githubusercontent.com/plotly/datasets/master/earthquakes-23k.csv",
    ),
    (
        "uber_rides.csv",
        "transport",
        "https://raw.githubusercontent.com/plotly/datasets/master/uber-rides-data1.csv",
    ),
    (
        "stockdata.csv",
        "finance",
        "https://raw.githubusercontent.com/plotly/datasets/master/stockdata.csv",
    ),
    (
        "weather.csv",
        "government",
        "https://raw.githubusercontent.com/plotly/datasets/master/2016-weather-data-seattle.csv",
    ),
    (
        "job_postings.csv",
        "hr",
        "https://raw.githubusercontent.com/plotly/datasets/master/hobbs-pearson-trials.csv",
    ),
    ("solar.csv", "energy", "https://raw.githubusercontent.com/plotly/datasets/master/solar.csv"),
    (
        "alcohol.csv",
        "healthcare",
        "https://raw.githubusercontent.com/fivethirtyeight/data/master/alcohol-consumption/drinks.csv",
    ),
    (
        "college_majors.csv",
        "education",
        "https://raw.githubusercontent.com/fivethirtyeight/data/master/college-majors/recent-grads.csv",
    ),
    (
        "airline_safety.csv",
        "insurance",
        "https://raw.githubusercontent.com/fivethirtyeight/data/master/airline-safety/airline-safety.csv",
    ),
    (
        "us_births.csv",
        "government",
        "https://raw.githubusercontent.com/fivethirtyeight/data/master/births/US_births_2000-2014_SSA.csv",
    ),
    (
        "police_killings.csv",
        "government",
        "https://raw.githubusercontent.com/fivethirtyeight/data/master/police-killings/police_killings.csv",
    ),
]

ok = 0
for name, industry, url in SOURCES:
    target = OUT / name
    try:
        # S310: the URL list above is a fixed literal of https endpoints.
        headers = {"User-Agent": "Mozilla/5.0 (evaluation)"}
        request = urllib.request.Request(url, headers=headers)  # noqa: S310
        with urllib.request.urlopen(request, timeout=45) as response:  # noqa: S310
            data = response.read()
        target.write_bytes(data)
        print(f"  OK   {name:24} {industry:16} {len(data):>10,} bytes")
        ok += 1
    except Exception as exc:
        print(f"  FAIL {name:24} {industry:16} {type(exc).__name__}: {str(exc)[:60]}")

print(f"\n{ok} of {len(SOURCES)} downloaded into {OUT}")
