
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
    # 1. Check common RSS image attributes
    for child in item.iter():
        tag = child.tag.split("}")[-1].lower()

        if tag in ("thumbnail", "content", "enclosure"):
            url = child.attrib.get("url", "")

            if url.startswith(("https://", "http://")):
                return url

    # 2. Check DEV.to cover_image and other image fields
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

    # 3. Extract image from HTML description/content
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
    date = article["date"].strftime("%b %d, %Y")

    image = article["image"]

    if image:
        thumbnail = (
            f'<a href="{link}">'
            f'<img src="{html.escape(image, quote=True)}" '
            f'alt="{title}" width="100%" />'
            f'</a>'
        )
    else:
        thumbnail = (
        '<p><sub>📰 Article preview</sub></p>'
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




def generate_readme(articles):
    rows = []

    for i in range(0, len(articles), 2):
        first = create_card(articles[i])

        if i + 1 < len(articles):
            second = create_card(articles[i + 1])
        else:
            second = '<td width="50%"></td>'

        rows.append(f"<tr>\n{first}\n{second}\n</tr>")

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
