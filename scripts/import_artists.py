import os
import argparse
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://migrartplatform.pl"
CATALOG_URL = BASE_URL + "/pl/artists/?order=asc"


def clean_url(url):
    parts = urlsplit(url)
    return urlunsplit((
        parts.scheme,
        parts.netloc,
        parts.path,
        parts.query,
        ""
    ))


def parse_artists(html):
    soup = BeautifulSoup(html, "html.parser")
    artists = {}

    cards = soup.select(
        ".listing-artists div[id^='post-']"
    )

    for card in cards:
        title = card.select_one("h3 a")

        if not title or not title.get("href"):
            continue

        name = title.get_text(strip=True)
        profile_url = clean_url(
            urljoin(BASE_URL, title["href"])
        )

        if not name:
            continue

        description_tag = card.select_one(
            ".arch-excerpt"
        )

        description = (
            description_tag.get_text(" ", strip=True)
            if description_tag else None
        )

        disciplines = list(dict.fromkeys(
            tag.get_text(strip=True)
            for tag in card.select(".arch-cat a")
        ))

        public_links = []

        for link in card.select(".arch-social-link"):
            href = link.get("href", "")
            classes = link.get("class", [])

            if "arch-social-link--contact" in classes:
                continue

            if not href.startswith(("https://", "http://")):
                continue

            link_type = "website"

            for platform in [
                "instagram",
                "facebook",
                "linkedin",
                "youtube",
                "vimeo"
            ]:
                if f"arch-social-link--{platform}" in classes:
                    link_type = platform
                    break

            item = {
                "type": link_type,
                "url": clean_url(href)
            }

            if item not in public_links:
                public_links.append(item)

        artists[profile_url] = {
            "name": name,
            "profile_url": profile_url,
            "description": description,
            "disciplines": disciplines,
            "public_links": public_links,
            "profile_type": "unknown",
            "country": "unknown",
            "is_active": True
        }

    return list(artists.values())


def print_summary(artists):
    print("\n--- IMPORT SUMMARY ---")
    print(f"Total unique profiles: {len(artists)}")

    for platform in [
        "instagram",
        "facebook",
        "website",
        "linkedin",
        "youtube",
        "vimeo"
    ]:
        count = sum(
            any(
                link["type"] == platform
                for link in artist["public_links"]
            )
            for artist in artists
        )

        print(f"Profiles with {platform}: {count}")

    print("\nSample profiles:")

    for artist in artists[:10]:
        disciplines = ", ".join(artist["disciplines"])
        print(f"- {artist['name']} | {disciplines}")


def save_to_supabase(artists):
    supabase_url = os.environ.get(
        "SUPABASE_URL", ""
    ).rstrip("/")

    supabase_key = os.environ.get(
        "SUPABASE_SECRET_KEY", ""
    )

    if not supabase_url or not supabase_key:
        raise RuntimeError(
            "Missing Supabase environment variables."
        )

    endpoint = (
        supabase_url
        + "/rest/v1/artist_profiles"
    )

    headers = {
        "apikey": supabase_key,
        "Content-Type": "application/json",
        "Prefer": (
            "resolution=ignore-duplicates,"
            "return=representation,"
            "missing=default"
        )
    }

    if supabase_key.startswith("eyJ"):
        headers["Authorization"] = (
            f"Bearer {supabase_key}"
        )

    print("\n--- SAVING TO SUPABASE ---")

    response = requests.post(
        endpoint,
        params={
            "on_conflict": "profile_url",
            "select": "id"
        },
        headers=headers,
        json=artists,
        timeout=60,
        allow_redirects=False
    )

    if not 200 <= response.status_code < 300:
        print(
            "Supabase HTTP status:",
            response.status_code
        )
        raise RuntimeError("Database import failed.")

    inserted = response.json()

    print(f"New profiles inserted: {len(inserted)}")
    print(
        "Existing profiles preserved:",
        len(artists) - len(inserted)
    )

    print("\nIMPORT COMPLETE")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--write",
        action="store_true",
        help="Save profiles to Supabase"
    )

    args = parser.parse_args()

    print(f"Fetching catalogue: {CATALOG_URL}")

    response = requests.get(
        CATALOG_URL,
        headers={"User-Agent": "MigrArtRadar/1.0"},
        timeout=30
    )

    response.raise_for_status()

    artists = parse_artists(response.text)

    if not artists:
        raise RuntimeError(
            "No artist profiles found."
        )

    print_summary(artists)

    if args.write:
        save_to_supabase(artists)
    else:
        print("\nDRY RUN COMPLETE")
        print("No data written to Supabase.")


if __name__ == "__main__":
    main()
