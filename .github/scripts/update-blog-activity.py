
import os
import re
import html
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse
from html.parser import HTMLParser


FEEDS = [
    ("Medium", os.getenv("MEDIUM_FEED", ""), "#02b875"),
    ("DEV.to", os.getenv("DEVTO_FEED", ""), "#0a0a0a"),
    ("Substack", os.getenv("SUBSTACK_FEED", ""), "#ff6719"),
]

README = "README.md"
START = "<!-- BLOG-ACTIVITY:START -->"
END = "<!-- BLOG-ACTIVITY:END -->"
MAX_ARTICLES = 5


# --------------------------------------------------
# HTML metadata parser for article thumbnails
# --------------------------------------------------

class ImageMetaParser(HTMLParser):

    def __init__(self):
        super().__init__()
        self.image = ""

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "meta":
            return

        attrs = dict(attrs)

        property_name = (
            attrs.get("property", "")
            or attrs.get("name", "")
        ).lower()

        if property_name in (
            "og:image",
            "og:image:url",
            "twitter:image",
            "twitter:image:src"
        ):
            content = attrs.get("content", "")

            if content.startswith(("https://", "http://")):
                self.image = content


# --------------------------------------------------
# Common helpers
# --------------------------------------------------

def get_text(element, names):
    for child in element.iter():
        tag = child.tag.split("}")[-1].lower()

        if tag in names and child.text:
            return child.text.strip()

    return ""


def parse_date(value):
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)

    try:
        result = parsedate_to_datetime(value)

        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)

        return result.astimezone(timezone.utc)

    except (ValueError, TypeError):
        pass

    try:
        result = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)

        return result.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)


# --------------------------------------------------
# Extract image from RSS (Medium / Substack)
# --------------------------------------------------

def get_image(item, description, base_url):

    for child in item.iter():
        tag = child.tag.split("}")[-1].lower()

        if tag in ("thumbnail", "content", "enclosure"):
            url = child.attrib.get("url", "")

            if url.startswith(("https://", "http://")):
                return url

    image_fields = {
        "cover_image",
        "social_image",
        "og_image",
        "image"
    }

    for child in item.iter():
        tag = child.tag.split("}")[-1].lower()

        if tag in image_fields and child.text:
            url = child.text.strip()

            if url.startswith(("https://", "http://")):
                return url

    patterns = [
        r'<img[^>]+src=["\']([^"\']+)["\']',
        r'<img[^>]+srcset=["\']([^"\']+)["\']'
    ]

    for pattern in patterns:
        match = re.search(pattern, description, re.IGNORECASE)

        if match:
            image_url = html.unescape(
                match.group(1).split(",")[0].split(" ")[0]
            )

            image_url = urljoin(base_url, image_url)

            if image_url.startswith(("https://", "http://")):
                return image_url

    return ""


# --------------------------------------------------
# Fetch Open Graph image from article page
# --------------------------------------------------

def get_page_image(article_url):

    if not article_url:
        return ""

    try:
        request = urllib.request.Request(
            article_url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; BlogActivityBot/1.0)"
            }
        )

        with urllib.request.urlopen(request, timeout=15) as response:
            page = response.read().decode("utf-8", errors="ignore")

        parser = ImageMetaParser()
        parser.feed(page)

        return parser.image

    except Exception as error:
        print(f"Could not extract page image: {error}")
        return ""


# --------------------------------------------------
# Fetch Medium and Substack RSS
# --------------------------------------------------

def fetch_feed(platform, feed_url, color):

    articles = []

    if not feed_url:
        return articles

    request = urllib.request.Request(
        feed_url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; BlogActivityBot/1.0)"
        }
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            root = ET.fromstring(response.read())

        for item in root.iter():

            tag = item.tag.split("}")[-1].lower()

            if tag not in ("item", "entry"):
                continue

            title = get_text(item, {"title"})
            link = ""

            for child in item:

                child_tag = child.tag.split("}")[-1].lower()

                if child_tag == "link":

                    link = child.attrib.get("href", "") or (
                        child.text.strip() if child.text else ""
                    )

                    if link:
                        break

            if not link:
                continue

            description = get_text(
                item,
                {"encoded", "description", "summary", "content"}
            )

            published = get_text(
                item,
                {"pubdate", "published", "updated", "date"}
            )

            published_date = parse_date(published)

            if published_date == datetime.min.replace(
                tzinfo=timezone.utc
            ):
                continue

            image = get_image(item, description, link)

            articles.append({
                "title": title or "Untitled article",
                "link": link,
                "platform": platform,
                "color": color,
                "date": published_date,
                "image": image,
            })

        print(f"{platform}: fetched {len(articles)} articles")

    except Exception as error:
        print(f"Could not fetch {platform}: {error}")

    return articles


# --------------------------------------------------
# Fetch DEV.to using its public API
# --------------------------------------------------

def fetch_devto():

    articles = []

    username = os.getenv("DEVTO_USERNAME", "").strip()

    # Automatically extract username from RSS URL if not provided
    if not username:

        feed_url = os.getenv("DEVTO_FEED", "")
        path = urlparse(feed_url).path.strip("/")
        parts = path.split("/")

        if len(parts) >= 2 and parts[0] == "feed":
            username = parts[1]

    if not username:
        print("DEV.to username not configured.")
        return articles

    params = urllib.parse.urlencode({
        "username": username,
        "per_page": 30
    })

    api_url = f"https://dev.to/api/articles?{params}"

    request = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; BlogActivityBot/1.0)",
            "Accept": "application/json"
        }
    )

    try:

        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(
                response.read().decode("utf-8")
            )

        for item in data:

            title = item.get("title", "Untitled article")
            link = item.get("url", "")

            if not link:
                continue

            published = (
                item.get("published_at")
                or item.get("published_timestamp")
            )

            published_date = parse_date(published)

            if published_date == datetime.min.replace(
                tzinfo=timezone.utc
            ):
                continue

            # DEV.to exposes cover images through its API
            image = (
                item.get("cover_image")
                or item.get("social_image")
                or ""
            )

            # If API has no cover image, inspect article metadata
            if not image:
                image = get_page_image(link)

            articles.append({
                "title": title,
                "link": link,
                "platform": "DEV.to",
                "color": "#0a0a0a",
                "date": published_date,
                "image": image,
            })

            print(
                f"DEV.to article: {title} | "
                f"Image: {'Found' if image else 'Not found'}"
            )

        print(f"DEV.to: fetched {len(articles)} articles")

    except Exception as error:
        print(f"DEV.to API error: {error}")

    return articles


# --------------------------------------------------
# Generate individual blog cards
# --------------------------------------------------


def create_card(article):

    title = html.escape(article["title"])
    link = html.escape(article["link"], quote=True)
    platform = html.escape(article["platform"])

    date = article["date"].strftime("%b %d, %Y")
    image = article["image"]

    # Fixed-size thumbnail for consistent cards
    if image:
        thumbnail = (
            f'<a href="{link}">'
            f'<img src="{html.escape(image, quote=True)}" '
            f'alt="{title}" '
            f'width="300" height="140" '
            f'style="width:300px; height:140px; object-fit:cover;" />'
            f'</a>'
        )
    else:
        thumbnail = (
            '<a href="' + link + '">'
            '<img src="https://placehold.co/600x280/161b22/58a6ff'
            '?text=Blog+Article" '
            'width="300" height="140" alt="Blog preview" />'
            '</a>'
        )

    return f"""
<td width="50%" valign="top">
  {thumbnail}
  <br/>
  <strong><a href="{link}">{title}</a></strong>
  <br/><br/>
  <sub>📝 {platform} &nbsp;·&nbsp; 📅 {date}</sub>
</td>
""".strip()



# --------------------------------------------------
# Generate README section
# --------------------------------------------------

def generate_readme(articles):

    rows = []

    for i in range(0, len(articles), 2):

        first = create_card(articles[i])

        if i + 1 < len(articles):
            second = create_card(articles[i + 1])
        else:
            second = '<td width="50%"></td>'

        rows.append(
            f"<tr>\n{first}\n{second}\n</tr>"
        )

    if rows:

        content = (
            '<table>\n'
            + '\n'.join(rows)
            + '\n</table>'
        )

    else:
        content = "_No recent blog posts found._"

    return f"""
{START}

## ✍️ Latest Writing & Articles

<p align="center">
  <sub>Latest publications from Medium, DEV.to & Substack</sub>
</p>

{content}

{END}
""".strip()


# --------------------------------------------------
# Update README
# --------------------------------------------------

def update_readme():

    articles = []

    # Fetch Medium and Substack from RSS
    for platform, url, color in FEEDS:

        if platform == "DEV.to":
            continue

        articles.extend(
            fetch_feed(platform, url, color)
        )

    # Fetch DEV.to through API
    articles.extend(fetch_devto())

    # Sort all platforms by publication datetime
    articles.sort(
        key=lambda item: item["date"],
        reverse=True
    )

    # Keep only the five newest articles globally
    articles = articles[:MAX_ARTICLES]

    with open(README, "r", encoding="utf-8") as file:
        readme = file.read()

    section = generate_readme(articles)

    pattern = re.compile(
        re.escape(START) + r".*?" + re.escape(END),
        re.DOTALL
    )

    if pattern.search(readme):

        readme = pattern.sub(
            lambda _: section,
            readme
        )

    else:

        readme = (
            readme.rstrip()
            + "\n\n"
            + section
            + "\n"
        )

    with open(README, "w", encoding="utf-8") as file:
        file.write(readme)

    print(
        f"Updated README with {len(articles)} recent blog posts."
    )


if __name__ == "__main__":
    update_readme()
