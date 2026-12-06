
import os
import re
import html
import urllib.request
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin


FEEDS = [
    ("Medium", os.getenv("MEDIUM_FEED", ""), "#02b875"),
    ("DEV.to", os.getenv("DEVTO_FEED", ""), "#0a0a0a"),
    ("Substack", os.getenv("SUBSTACK_FEED", ""), "#ff6719"),
]

README = "README.md"
START = "<!-- BLOG-ACTIVITY:START -->"
END = "<!-- BLOG-ACTIVITY:END -->"
MAX_ARTICLES = 5


def get_text(element, names):
    for child in element.iter():
        tag = child.tag.split("}")[-1].lower()
        if tag in names and child.text:
            return child.text.strip()
    return ""


def get_image(item, description, base_url):
    # RSS media:thumbnail / media:content
    for child in item.iter():
        tag = child.tag.split("}")[-1].lower()

        if tag in ("thumbnail", "content", "enclosure"):
            url = child.attrib.get("url", "")
            if url and re.match(r"^https?://", url):
                return url

    # Images embedded in article descriptions
    match = re.search(
        r'<img[^>]+src=["\']([^"\']+)["\']',
        description,
        re.IGNORECASE
    )

    if match:
        image_url = urljoin(base_url, html.unescape(match.group(1)))
        if image_url.startswith(("https://", "http://")):
            return image_url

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
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)
        return result.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)


def fetch_feed(platform, feed_url, color):
    articles = []

    if not feed_url:
        return articles

    request = urllib.request.Request(
        feed_url,
        headers={"User-Agent": "GitHub-Blog-Activity/1.0"}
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
                item, {"encoded", "description", "summary", "content"}
            )

            published = get_text(
                item, {"pubdate", "published", "updated", "date"}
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

    except Exception as error:
        print(f"Could not fetch {platform}: {error}")

    return articles


def create_card(article):
    title = html.escape(article["title"])
    link = html.escape(article["link"], quote=True)
    platform = html.escape(article["platform"])
    color = article["color"]

    date = article["date"].strftime("%b %d, %Y")
    date_iso = article["date"].strftime("%Y-%m-%d")

    if article["image"]:
        thumbnail = f"""
        <img src="{html.escape(article['image'], quote=True)}"
             width="100%" height="150"
             style="object-fit:cover;border-radius:8px;"
             alt="{title}" />
        """
    else:
        thumbnail = """
        <div style="height:150px;background:#161b22;
                    border-radius:8px;"></div>
        """

    return f"""
    <td width="50%" valign="top" style="padding:10px;">
      <a href="{link}" style="text-decoration:none;">
        {thumbnail}
      </a>
      <p>
        <a href="{link}" style="text-decoration:none;">
          <strong>{title}</strong>
        </a>
      </p>
      <p>
        <a href="{link}" style="text-decoration:none;">
          <span style="background:{color};color:#fff;
                       padding:4px 9px;border-radius:12px;
                       font-size:11px;">
            {platform}
          </span>
        </a>
        &nbsp;
        <sub>{date}</sub>
      </p>
    </td>
    """


def generate_readme(articles):
    cards = []

    for i in range(0, len(articles), 2):
        first = create_card(articles[i])

        if i + 1 < len(articles):
            second = create_card(articles[i + 1])
        else:
            second = '<td width="50%"></td>'

        cards.append(f"<tr>{first}{second}</tr>")

    if not cards:
        content = "_No recent blog posts found._"
    else:
        content = (
            '<table width="100%" border="0">'
            + "".join(cards)
            + "</table>"
        )

    return f"""
{START}
## ✍️ Latest Writing & Articles

<sub>Recent publications across Medium, DEV.to and Substack</sub>

{content}

{END}
""".strip()


def update_readme():
    articles = []

    for platform, url, color in FEEDS:
        articles.extend(fetch_feed(platform, url, color))

    # Sort globally by publication datetime, newest first
    articles.sort(key=lambda item: item["date"], reverse=True)

    # Keep only the five most recent publications
    articles = articles[:MAX_ARTICLES]

    with open(README, "r", encoding="utf-8") as file:
        readme = file.read()

    section = generate_readme(articles)

    pattern = re.compile(
        re.escape(START) + r".*?" + re.escape(END),
        re.DOTALL
    )

    if pattern.search(readme):
        readme = pattern.sub(lambda _: section, readme)
    else:
        readme = readme.rstrip() + "\n\n" + section + "\n"

    with open(README, "w", encoding="utf-8") as file:
        file.write(readme)

    print(f"Updated README with {len(articles)} recent blog posts.")


if __name__ == "__main__":
    update_readme()
