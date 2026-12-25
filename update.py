#!/usr/bin/env python3
"""每日更新 Aix AltStore 源。

1. 拉取多个免费开源源，合并新增应用（跳过黑名单里的改版/破解类应用），
   并用上游较新的版本信息刷新已有条目；已有中文说明不被上游英文覆盖，
   上游新应用若无中文说明先保留原文并打印待补清单。
2. 遍历源里每个应用，从 downloadURL 解析出 GitHub 仓库，查最新 release；
   若 release 发布时间晚于当前版本日期且附带 .ipa，则更新 versions 首项。
"""
import json
import os
import re
import sys
import urllib.request

SOURCE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "source.json")
PREVIEW_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "preview.json")
SOURCE_NAME = "Aix"
SOURCE_ICON_URL = "https://raw.githubusercontent.com/Aix00026/Aix/main/icon.jpg"
# 每日合并的免费开源源：(网址, 只收这些应用名或 None=全收, 额外屏蔽名)
UPSTREAM_SOURCES = [
    ("https://raw.githubusercontent.com/bebound/AltGallery/refs/heads/master/all-apps.json", None, set()),
    ("https://community-apps.sidestore.io/sidecommunity.json", None, {"unc0ver", "XPatcher", "PPSSPP"}),
    ("https://kb01111.github.io/Sideload-Sources/source.json", None,
     {"Twitter/X Mods (BHTwitter + NeoFreeBird)", "Apollo (Patched)", "YouProEXTRA / YTKACE",
      "TwitchMods", "Discord Mods (Unbound / KettuTweak)", "BHInstagram", "FullGram",
      "AppDB", "Misaka", "ModMyIPA", "PPSSPP", "Roam Control"}),
    ("https://static.lucas04.top/altstore.json", None, {"PPSSPP", "Zhihu--"}),
    ("https://apps.altstore.io/", {"Delta", "Clip"}, set()),
    ("https://alt.getutm.app", {"UTM SE"}, set()),
    ("https://altstore.oatmealdome.me", {"DolphiniOS"}, set()),
    ("https://burritosoftware.github.io/altstore/channels/burritosource.json", {"iNDS", "Thermometer"}, set()),
    ("https://randomblock1.com/altstore/apps.json", {"Kodi", "Rewound"}, set()),
    ("https://raw.githubusercontent.com/Dan1elTheMan1el/IOS-Repo/refs/heads/main/altstore-repo.json",
     {"LiveRedirect", "Get More Ram", "ByeTunes", "SUMEE! Lite", "EnsWilde", "JESSI"}, set()),
    ("https://raw.githubusercontent.com/Nyasami/Ksign/refs/heads/main/repo.json", None, set()),
    ("https://buildbot.libretro.com/stable/altstore.json", None, set()),
    ("https://provenance-emu.com/apps.json", None, set()),
    ("https://ish.app/altstore.json", None, set()),
]
# 改版/破解类应用，不收录
BLOCKLIST = {"Apollo for Reddit", "NeoFreeBird", "Unbound", "YouProEXTRA"}
BLOCK_PAT = re.compile(r"(\+\+|crack|tweak|reborn|unlocked|premium|解锁|破解|内购)", re.I)


def has_zh(text):
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def sort_key(app):
    # A-Z 排序（不分大小写）；数字/中文名排在字母之后
    name = app.get("name", "")
    return (0, name.lower()) if name[:1].isascii() and name[:1].isalpha() else (1, name)


def fetch_json(url):
    headers = {"User-Agent": "aix-updater", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def parse_repo(download_url):
    m = re.match(r"https://github\.com/([^/]+)/([^/]+)/releases/download/", download_url or "")
    return (m.group(1), m.group(2)) if m else None


def pick_ipa(assets, old_url):
    ipas = [a for a in assets if a["name"].lower().endswith(".ipa")]
    if not ipas:
        return None
    old_name = (old_url or "").rsplit("/", 1)[-1].lower()
    # 优先与旧文件名最像的（去掉版本号后比较），其次排除 tvOS/watch 变体
    def score(a):
        name = a["name"].lower()
        s = 0
        stem = re.sub(r"[\d._\-v]+", "", name)
        old_stem = re.sub(r"[\d._\-v]+", "", old_name)
        if stem and stem == old_stem:
            s += 4
        if "tvos" in name or "watch" in name:
            s -= 2
        if "ios" in name or "iphone" in name:
            s += 1
        return s

    return max(ipas, key=score)


def version_from_tag(tag):
    v = tag.strip().lstrip("vV")
    return v if re.match(r"^\d+(\.\d+)*([.\-_].*)?$", v) else None


# ---------- 预览版 preview.json：只留展示字段，剥离一切下载链接 ----------
_PREVIEW_APP_KEYS = ("name", "bundleIdentifier", "developerName", "subtitle",
                     "localizedDescription", "iconURL", "screenshots", "screenshotURLs",
                     "tintColor", "category")
_PREVIEW_VERSION_KEYS = ("version", "date", "size", "minOSVersion")
_DOWNLOAD_LINK_PAT = re.compile(
    r"https?://\S*(?:\.ipa\b|/releases/download/)\S*", re.I)


def _scrub_text(text):
    if not isinstance(text, str):
        return text
    return _DOWNLOAD_LINK_PAT.sub("（激活后可见下载链接）", text)


def make_preview(source):
    """从完整 source 生成公开预览：无 downloadURL、无仓库字段、正文下载链接打码。"""
    apps = []
    for app in source.get("apps", []):
        item = {k: app[k] for k in _PREVIEW_APP_KEYS if k in app}
        if "localizedDescription" in item:
            item["localizedDescription"] = _scrub_text(item["localizedDescription"])
        versions = []
        for v in (app.get("versions") or [])[:1]:
            versions.append({k: v[k] for k in _PREVIEW_VERSION_KEYS if k in v})
        if versions:
            item["versions"] = versions
        apps.append(item)
    return {
        "name": source.get("name", SOURCE_NAME),
        "subtitle": source.get("subtitle", ""),
        "description": _scrub_text(source.get("description", "")),
        "iconURL": source.get("iconURL", SOURCE_ICON_URL),
        "tintColor": source.get("tintColor", "#3B82F6"),
        "preview": True,
        "apps": apps,
    }


def write_preview(source):
    with open(PREVIEW_PATH, "w", encoding="utf-8") as f:
        json.dump(make_preview(source), f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已写入 {PREVIEW_PATH}，共 {len(source.get('apps', []))} 个应用（无下载链接）")


def main():
    with open(SOURCE_PATH, encoding="utf-8") as f:
        source = json.load(f)
    changed_icon = False
    if source.get("name") != SOURCE_NAME:
        source["name"] = SOURCE_NAME
        changed_icon = True
    if source.get("iconURL") != SOURCE_ICON_URL:
        source["iconURL"] = SOURCE_ICON_URL
        changed_icon = True
    apps = source["apps"]
    by_bundle = {a["bundleIdentifier"]: a for a in apps}
    changed = changed_icon

    # 1. 合并各上游源新应用 / 刷新已有条目（保留已有中文说明）
    have_names = {re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", a["name"].lower()) for a in apps}
    pending_zh = []
    for url, allow, block in UPSTREAM_SOURCES:
        try:
            upstream = fetch_json(url)
        except Exception as e:  # noqa: BLE001
            print(f"拉取上游源失败，跳过 {url}: {e}", file=sys.stderr)
            continue
        for app in upstream.get("apps", []):
            name = app.get("name") or ""
            if allow is not None and name not in allow:
                continue
            if name in BLOCKLIST or name in block or BLOCK_PAT.search(name):
                continue
            bid = (app.get("bundleIdentifier") or "").strip()
            if not bid:
                continue
            existing = by_bundle.get(bid)
            if existing is None:
                if re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", name.lower()) in have_names:
                    continue
                versions = app.get("versions") or []
                dl = (versions[0].get("downloadURL") if versions else "") or app.get("downloadURL") or ""
                if not dl.startswith("http") or ".ipa" not in dl.lower():
                    continue
                if not versions:
                    app["versions"] = [{"version": str(app.get("version") or "1.0"),
                                         "date": app.get("versionDate") or "2026-01-01T00:00:00Z",
                                         "downloadURL": dl, "size": int(app.get("size") or 0)}]
                else:
                    app["versions"] = versions[:1]
                for k, dv in [("developerName", ""), ("subtitle", ""), ("localizedDescription", ""),
                              ("iconURL", ""), ("tintColor", "#0A84FF"), ("category", "utilities")]:
                    app.setdefault(k, dv)
                apps.append(app)
                by_bundle[bid] = app
                have_names.add(re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", name.lower()))
                changed = True
                print(f"新增应用: {name}")
                if not has_zh(app.get("subtitle")) or not has_zh(app.get("localizedDescription")):
                    pending_zh.append(name)
            else:
                new_date = (app.get("versions") or [{}])[0].get("date", "")
                old_date = (existing.get("versions") or [{}])[0].get("date", "")
                if new_date > old_date:
                    keep = {k: existing.get(k) for k in ("subtitle", "localizedDescription")
                            if has_zh(existing.get(k))}
                    existing.update(app)
                    existing.update(keep)  # 中文说明不被上游英文覆盖
                    changed = True
                    print(f"上游刷新: {name}")
    if pending_zh:
        print("待补中文说明: " + ", ".join(pending_zh))

    # 2. 逐个查 GitHub 最新 release
    for app in apps:
        versions = app.get("versions") or []
        if not versions:
            continue
        current = versions[0]
        repo = parse_repo(current.get("downloadURL", ""))
        if not repo:
            continue
        try:
            release = fetch_json(
                f"https://api.github.com/repos/{repo[0]}/{repo[1]}/releases/latest"
            )
        except Exception as e:  # noqa: BLE001
            print(f"{app['name']}: 查 release 失败 {e}", file=sys.stderr)
            continue
        published = release.get("published_at") or ""
        if published <= (current.get("date") or ""):
            continue
        asset = pick_ipa(release.get("assets", []), current.get("downloadURL", ""))
        if not asset:
            continue
        version = version_from_tag(release.get("tag_name", "")) or current["version"]
        if asset["browser_download_url"] == current.get("downloadURL"):
            continue
        print(f"更新 {app['name']}: {current['version']} -> {version}")
        current.update(
            {
                "version": version,
                "date": published,
                "downloadURL": asset["browser_download_url"],
                "size": asset["size"],
            }
        )
        changed = True

    apps.sort(key=sort_key)
    write_preview(source)
    if changed:
        with open(SOURCE_PATH, "w", encoding="utf-8") as f:
            json.dump(source, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"已写入 {SOURCE_PATH}，共 {len(apps)} 个应用")
    else:
        print("无变化")


if __name__ == "__main__":
    main()
