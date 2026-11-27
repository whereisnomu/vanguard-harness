"""Read the public Telegram embed supplied by the user; never requires account access."""
import html
import re
import urllib.request
from pathlib import Path

url = "https://t.me/frontendnoteschannel_ru/6119?embed=1&mode=tme"
raw = urllib.request.urlopen(url, timeout=25).read().decode()
root = Path(__file__).resolve().parents[1] / ".tools"
(root / "telegram-6119.html").write_text(raw, encoding="utf-8")
match = re.search(r'<div class="tgme_widget_message_text[^>]*>(.*?)</div>', raw, re.S)
print(html.unescape(re.sub("<[^>]+>", " ", match.group(1))) if match else "No message text found")
print(re.findall(r'href="(https?[^\"]+)"', raw)[-30:])
