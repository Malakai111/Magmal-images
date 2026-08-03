import urllib.request, re

ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
urls = ["https://discord.com/channels/@me", "https://discord.com/"]
for url in urls:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=25) as r:
            status = r.status
            html = r.read().decode("utf-8", "replace")
    except Exception as e:
        print(f"--- {url} ---")
        print("ERROR:", e)
        continue
    print(f"--- {url} (status {status}, len {len(html)}) ---")
    print("app-mount id present:", bool(re.search(r'id=["\']app-mount["\']', html)))
    print("app id present:", bool(re.search(r'id=["\']app["\']', html)))
    print("webpackChunkdiscord_app present:", "webpackChunkdiscord_app" in html)
    print("DiscordSpine present:", "DiscordSpine" in html)
    # show context around any app-mount
    m = re.search(r'id=["\']app-mount["\']', html)
    if m:
        print("app-mount context:", html[m.start()-40:m.start()+60])
