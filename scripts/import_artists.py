import os
import time
import argparse
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://migrartplatform.pl"
CATALOG_URL = BASE_URL + "/pl/artists/"
MAX_PAGES = 1

session = requests.Session()
session.headers.update({
    "User-Agent": "MigrArtRadar/1.0"
})


def clean_url(url):
    parts = urlsplit(url)
    return urlunsplit((
        parts.scheme,
        parts.netloc,
        parts.path,
        parts.query,
        ""
    ))


def get_page_url(page):
    if page == 1:
        return CATALOG_URL + "?order=asc"

    return (
        CATALOG_URL
        + f"page/{page}/?order=asc"
    )


def parse_artists(html):
    soup = BeautifulSoup(html, "html.parser")
    artists = []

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

        artists.append({
            "name": name,
            "profile_url": profile_url,
            "description": description,
            "disciplines": disciplines,
            "public_links": public_links
        })

    has_next = bool(
        soup.select_one('link[rel="next"]')
    )

    return artists, has_next


def fetch_all_artists():
    all_artists = {}

    for page in range(1, MAX_PAGES + 1):
        url = get_page_url(page)

        print(f"Fetching page {page}: {url}")

        response = session.get(
            url,
            timeout=30
        )
        response.raise_for_status()

        artists, has_next = parse_artists(
            response.text
        )

        if not artists:
            raise RuntimeError(
                f"No artist profiles found on page {page}."
            )

        new_count = 0

        for artist in artists:
            key = artist["profile_url"]

            if key not in all_artists:
                new_count += 1

            all_artists[key] = artist

        print(
            f"Page {page}: "
            f"{len(artists)} profiles, "
            f"{new_count} new"
        )

        if new_count == 0:
            raise RuntimeError(
                "Repeated catalogue page detected."
            )

                if not has_next or page == MAX_PAGES:
            return list(all_artists.values())

        time.sleep(2)

    raise RuntimeError(
        "Page limit reached. Import stopped."
    )


def print_summary(artists):
    instagram = sum(
        any(
            link["type"] == "instagram"
            for link in artist["public_links"]
        )
        for artist in artists
    )

    facebook = sum(
        any(
            link["type"] == "facebook"
            for link in artist["public_links"]
        )
        for artist in artists
    )

    websites = sum(
        any(
            link["type"] == "website"
            for link in artist["public_links"]
        )
        for artist in artists
    )

    print("\n--- IMPORT SUMMARY ---")
    print(f"Total unique profiles: {len(artists)}")
    print(f"Profiles with Instagram: {instagram}")
    print(f"Profiles with Facebook: {facebook}")
    print(f"Profiles with websites: {websites}")

    print("\nSample profiles:")

    for artist in artists[:10]:
        print(
            f"- {artist['name']} | "
            f"{', '.join(artist['disciplines'])}"
        )


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--local-file",
        help="Test using a saved HTML file"
    )

    args = parser.parse_args()

    if args.local_file:
        with open(
            args.local_file,
            encoding="utf-8"
        ) as file:
            artists, _ = parse_artists(file.read())
    else:
        artists = fetch_all_artists()

    if not artists:
        raise RuntimeError(
            "No artists found."
        )

    print_summary(artists)

    print("\nDRY RUN COMPLETE")
    print("No data written to Supabase.")


if __name__ == "__main__":
    main()
