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
SIGNERS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "signers.json")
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
    # laincat 源混有改版/成人聚合，只收逐个核实过的开源应用
    ("https://raw.githubusercontent.com/laincat/AltStore/main/apps.json",
     {"CupO-X", "Helix", "PicaComic", "Placard", "Venera Prime", "Venera-SSR",
      "VeneraX", "Vesper"}, set()),
    ("https://raw.githubusercontent.com/aloosely/bluebox/main/source.json", {"Bluebox"}, set()),
    # vaeann 源混有改版/成人/无许可证条目，只收逐个核实许可证+正式release的
    ("https://raw.githubusercontent.com/Eabusham2/altsource/main/apps.json",
     {"Motion Camera", "PocketPilot"}, set()),
    ("https://raw.githubusercontent.com/vaeann/AltSource/main/apps-all.json",
     {'Pinna', 'Livebox', 'AetherPS4', '盒签', 'EchoKeep', 'AltBridge', 'NS Connect', 'XMGO', 'Tamio', 'Lyric Float', 'Enji', 'Radar', '屏幕翻译', 'TiebaArc', 'Lyrenne', 'StarScout', '再漫画X', 'Plozz', 'Harbor', 'OpenCode', 'DarkSpeed', 'iPlay5', 'Bangumi', 'Roost', 'PiPixiv', 'Songloft', 'Prisim', 'VelaIPA', 'Shazarr', 'MTune', '拾云 Shiyun', 'Spektra Cam', 'Kite Maps', '净窗', 'FlyEQ', 'OmniDive', 'DF Download Manager', 'Proxly', 'EvictLib', '墨阅', 'iosdm', 'PiliPod', 'TailRemote', 'EirenYu', 'Klover', 'BattLab', 'RoyM音乐', 'Tether', 'Spanani Store', '仪表投屏 DashCast', 'AltLoad', 'CyIME', '媒体魔盒', 'Aloha', 'Pilah', 'Chogumi', 'Local Typeless', 'Phonebox for iOS', 'iLoader X', 'Polaris', '知简', 'Blazify', 'HuaSideload', '乌龙', 'Skerry', 'Sonalis', '小特盒子', 'Appwright', 'iDesk', '天使动漫 TSDM', 'Bookself', 'NinebotMirror', 'Signer', 'Lily', 'LumiTV', 'Uaena Music', 'Pexiov'}, set()),
    # 2026-12-25深挖：LightSB合并源混改版/成人，只收核实许可证的
    ("https://raw.githubusercontent.com/LightSB/altstore-source/main/source.json",
     {"Absorb","Airhand","Anx Reader","ARMSX3","Conduit","FluxDO","FluxDown","Fushi","Luker","MarcoMovie","Metrolist","NipaPlay-Reload","oneAnime","OpenCode Mobile","Poki","ReadAware","Saber"}, set()),
    ("https://raw.githubusercontent.com/FriesI23/altstore-repo/master/_site/repo/source.json", {"Table Habit"}, set()),
    ("https://raw.githubusercontent.com/warpscout-x/warpscout-x.github.io/main/apps.json", {"WarpScout-X"}, set()),
    ("https://github.com/OpenStrap/edge/releases/latest/download/apps.json", {"OpenStrap Edge"}, set()),
    ("https://raw.githubusercontent.com/aircards-org/aircard-next/main/apps.json", {"AirCard Next"}, set()),
    ("https://github.com/xheiop/Peerdeck/releases/latest/download/altstore.json", {"Peerdeck"}, set()),
    ("https://thatsfguy.github.io/reticulum-mobile-app/altstore.json", {"Reticulum"}, set()),
    ("https://kototoro-app.github.io/Kototoro/altstore/release.json", {"Kototoro"}, set()),
    ("https://github.com/saschb2b/Mega-Man-Battle-Network-Cyberworld-Endless/releases/latest/download/altstore-source.json", {"Cyberworld Endless"}, set()),
    ("https://github.com/vVKamiVv/Open-Catbox-Project/releases/latest/download/altstore.json", {"Open Catbox"}, set()),
    ("https://raw.githubusercontent.com/sithewok13-dev/TheForceEngine/ios/packaging/ios/altstore-source.json", {"Dark Forces"}, set()),
    # rebelancap游戏移植：需自备正版游戏文件，只收许可证核实的
    ("https://raw.githubusercontent.com/rebelancap/all-ports/main/apps-ios.json",
     {"Quake","q2repro","Quake III Arena","Ship of Harkinian","2 Ship 2 Harkinian","SpaghettiKart","Starship","Lighthouse","Ghostship","PaperBoat","Apotris","GoldenEye 007","openQ4","007: NightFire"}, set()),
    # ztoooooo源混改版/定位/成人，只收核实的
    ("https://raw.githubusercontent.com/ztoooooo/sidestore/main/source-direct.json",
     {"GlassForSlabs","XeniOS","PortQuarry","AnymeX","Flake","Sphere","iTransmission"}, set()),
    ("https://linkpass888.github.io/Sideload/source.json", {"PPSign"}, set()),
    ("https://raw.githubusercontent.com/RipeStore/altmaker/main/AltMaker.json",
     {"Session","Jellify","Robrix","Yaabsa","NeoBili","Nyora","Navic","Veeb","MeloCafe","Geode","C64 Commander","Harbour","UniSSH","gterm","KittenTTS","BetterAttend","Violetta","Seanime","Kryptos","Meowstache","Masterpiece","Notes:","Dungeon Master Tool","Suwatte","Arrmate","Screen Remote","Tethercam","Scripta","Ampersand","Decantra","Sonar","Skein","ramus","Omni for pyLoad","Maestro Mobile","Aventuras","LensLink","Scyphomote","StikPair","Nightfall Sleep","OpenAgentd","Offdesk","Voxline","LatentJam","Kant","An1me Tracker","Torrent Control","CamGrid","AniHyou","gase","Lantern","BrownBear","Gevun","Seekarr","VNDS","Velunivo","Monolith","Dream Catcher","Paper Comic","ATBA","IKEMEN Go","Anker","LecCheck","DreamPlayer","Modu","nori","SwiftyBox","Rust DICOM Station","Flux","CrisperWeaver","Kavi","Syncara","Shefu","Riffhouse","Ito","Linkwarden","Concat","Foxlations","Pomly","Cuda","Airclone","OwLens","Surge XT","Reverse Panels","Spor","GitWriter","DSH Tether","LANreader","NOOP","LFssh","Ozen","Air","AirDash","Chromasmith","PicStrip","Naviamp","Namma Wallet","Yet Another LuCI App","atolla","Phoebe","freepiv","mLabeler","Cupola","Orfeo","LastStats","PicGuard Pro"}, set()),
    ("https://raw.githubusercontent.com/iyanmahbub/OmniSource/main/apps.json",
     {"BlueWallet","Chatsen","Cosmos Music Player","Eclipse","Hanami","JellyBook","Otraku","Synkplay","qBitController","PikaTorrent","AnimeGen"}, set()),
    ("https://raw.githubusercontent.com/yebuwudong/ipa-source/main/dist/source.json",
     {"弦外 Overtone","NoOdyssey","Piko"}, set()),
    ("https://connect.sidestore.io/apps.json",
     {"Ferrite","GearGlimpseRevolution"}, set()),
]
# 新增应用中文简介（上游英文/泛称时覆盖）
ZH_INTRO = {
    "CupO-X": ("全平台极简影院播放器", "CupO-X 是开源跨平台影院端，支持 macOS、Windows、iOS、Android 与 Android TV，界面极简，适合播放自有影音资源。"),
    "Helix": ("游戏库与应用运行器", "Helix 是开源的主机风游戏库，把 iPhone/iPad 上的游戏和应用做成卡带式收藏陈列，方便集中打开和管理。"),
    "PicaComic": ("多源漫画阅读器", "PicaComic 是开源多图源漫画阅读器（Flutter），支持多个漫画源、收藏与阅读记录。"),
    "Placard": ("PosterBoard 壁纸管理", "Placard 是开源壁纸管理工具，用于 iOS 26+ 的 PosterBoard 壁纸导入与管理。"),
    "Venera Prime": ("多图源漫画阅读器", "Venera Prime 是开源多图源漫画阅读器，支持图源扩展、收藏、历史与本地漫画。"),
    "Venera-SSR": ("带 AI 上色超分的漫画阅读器", "Venera-SSR 是开源漫画阅读器，带本地 AI 上色、Anime4K 超分与 OCR 翻译。"),
    "VeneraX": ("增强版多图源漫画阅读器", "VeneraX 是基于 Venera 增强的开源跨平台漫画阅读器，支持多图源与 AI 翻译。"),
    "Vesper": ("支持扩展的媒体播放器", "Vesper 是开源 iOS 媒体内容中心/播放器，支持扩展源，适用于 iPhone 与 iPad。"),
    "Bluebox": ("自有片源影视播放器", "Bluebox 是开源影视播放器，播放自己的片源：支持 Stremio 插件、种子、Jellyfin 与本地文件。"),
    "T-Box": ("TorBox 非官方客户端", "T-Box 是开源的 TorBox 非官方 iPhone 客户端（SwiftUI），管理种子与网络下载。"),
    "Motion Camera": ("移动侦测录像相机", "Motion Camera 是开源相机应用，检测到画面移动时自动录制片段。"),
    "PocketPilot": ("本地 AI 助手", "PocketPilot 是开源本地 AI 助手应用，可调用 iPhone 本机工具完成任务。"),
    "Motion Camera": ("移动侦测录像相机", "Motion Camera 是开源相机应用，检测到画面移动时自动录制片段。"),
    "PocketPilot": ("本地 AI 助手", "PocketPilot 是开源本地 AI 助手应用，可调用 iPhone 本机工具完成任务。"),
    "Absorb": ("Audiobookshelf有声书客户端", "Absorb 是开源跨平台有声书客户端，连接自有 Audiobookshelf/BookOrbit 服务器听书。"),
    "Airhand": ("低延迟远程桌面", "Airhand 是开源远程桌面工具，QUIC 传输、低延迟，适合远程操控电脑。"),
    "Anx Reader": ("AI电子书阅读器", "Anx Reader 是开源电子书阅读器，支持多种格式与 AI 辅助阅读。"),
    "ARMSX3": ("PS3模拟器移植", "ARMSX3 是开源 PS3 模拟器 ARM64 移植，需自备正版游戏文件，性能要求高。"),
    "Conduit": ("AI对话客户端", "Conduit 是开源 AI 对话客户端，可接 Open WebUI、LibreChat 与 OpenAI 兼容接口。"),
    "FluxDO": ("Linux.do第三方客户端", "FluxDO 是开源的 Linux.do 论坛第三方客户端。"),
    "FluxDown": ("多协议下载管理器", "FluxDown 是开源下载管理器，支持 HTTP/FTP/BitTorrent 磁力与 HLS/DASH 流媒体。"),
    "Fushi": ("沉浸式语言学习阅读器", "Fushi 是开源语言学习工具，EPUB 阅读加视频字幕查词。"),
    "Luker": ("LLM角色对话前端", "Luker 是开源大模型前端，面向进阶用户的角色对话界面。"),
    "MarcoMovie": ("多端媒体播放器", "MarcoMovie 是开源多端播放器，支持自有媒体库与多种协议。"),
    "Metrolist": ("YouTube Music客户端", "Metrolist 是开源 YouTube Music 第三方客户端，Material 设计。"),
    "NipaPlay-Reload": ("本地视频播放器", "NipaPlay-Reload 是开源跨平台本地视频播放器，支持弹幕等功能。"),
    "oneAnime": ("看番应用", "oneAnime 是开源看番应用，简洁无广告、带弹幕。"),
    "OpenCode Mobile": ("OpenCode移动客户端", "OpenCode Mobile 是开源移动端，用于连接 OpenCode 服务器编程。"),
    "Poki": ("开源手机智能体", "Poki 是开源智能体应用，可在 iPhone 上执行自动化任务。"),
    "ReadAware": ("电子书阅读与书库", "ReadAware 是开源阅读应用，集书库管理与阅读于一体。"),
    "Saber": ("手写笔记应用", "Saber 是开源跨平台手写笔记应用，支持手写与绘图。"),
    "Table Habit": ("习惯打卡应用", "Table Habit 是开源习惯追踪应用，支持评分、WebDAV 同步与本地优先。"),
    "WarpScout-X": ("WARP节点诊断工具", "WarpScout-X 是开源 Cloudflare WARP 端点诊断与配置导出工具。"),
    "OpenStrap Edge": ("穿戴健康数据应用", "OpenStrap Edge 是开源穿戴健康应用，查看与分析健康数据。"),
    "AirCard Next": ("Wallet卡面生成", "AirCard Next 是开源工具，生成 Apple Wallet 卡面。"),
    "Peerdeck": ("下载器远程控制", "Peerdeck 是开源遥控应用，管理 qBittorrent/Transmission/Flood 下载。"),
    "Reticulum": ("离线加密消息", "Reticulum 是开源离线加密 mesh 消息应用，无网也能通信。"),
    "Kototoro": ("漫画小说阅读器", "Kototoro 是开源阅读器，支持漫画、小说与视频内容源。"),
    "Cyberworld Endless": ("同人roguelike游戏", "Cyberworld Endless 是开源同人 roguelike 游戏。"),
    "Open Catbox": ("Switch游戏运行工具", "Open Catbox 是开源工具，需自备正版 Switch 游戏 dump 才能运行。"),
    "Dark Forces": ("星球大战射击游戏移植", "Dark Forces 是开源引擎移植，需自备正版游戏文件。"),
    "Quake": ("雷神之锤移植", "Quake 开源引擎 iOS 移植，需自备正版游戏文件。"),
    "q2repro": ("雷神之锤2移植", "q2repro 是 Quake II 开源引擎移植，需自备正版游戏文件。"),
    "Quake III Arena": ("雷神之锤3移植", "Quake III Arena 开源引擎移植，需自备正版游戏文件。"),
    "Ship of Harkinian": ("塞尔达时之笛移植", "Ship of Harkinian 是开源移植，需自备正版游戏文件。"),
    "2 Ship 2 Harkinian": ("塞尔达姆吉拉面具移植", "2 Ship 2 Harkinian 是开源移植，需自备正版游戏文件。"),
    "SpaghettiKart": ("马里奥赛车64移植", "SpaghettiKart 是开源移植，需自备正版游戏文件。"),
    "Starship": ("星际火狐64移植", "Starship 是开源移植，需自备正版游戏文件。"),
    "Lighthouse": ("班卓熊大冒险移植", "Lighthouse 是开源移植，需自备正版游戏文件。"),
    "Ghostship": ("马里奥64移植", "Ghostship 是开源移植，需自备正版游戏文件。"),
    "PaperBoat": ("纸片马里奥移植", "PaperBoat 是开源移植，需自备正版游戏文件。"),
    "Apotris": ("俄罗斯方块类游戏", "Apotris 是开源方块消除游戏，玩法丰富。"),
    "GoldenEye 007": ("黄金眼007移植", "GoldenEye 007 开源重编译移植，需自备正版游戏文件。"),
    "openQ4": ("雷神之锤4移植", "openQ4 是 Quake 4 开源引擎移植，需自备正版游戏文件。"),
    "007: NightFire": ("007夜火移植", "007: NightFire 开源重编译移植，需自备正版游戏文件。"),
    "Venera": ("多图源漫画阅读器", "Venera 是开源多图源漫画阅读器，支持图源扩展、收藏、历史与 WebDAV 同步。"),
    "Zeus": ("比特币闪电网络钱包", "Zeus 是开源比特币闪电网络钱包，可连接自有节点收发闪电支付。"),
    "Monal": ("XMPP即时通讯客户端", "Monal 是开源 XMPP 聊天客户端，支持多账号与端到端加密。"),
    "CrossDesk Mobile": ("远程桌面与终端", "CrossDesk Mobile 是开源远程桌面应用，支持 P2P 与 SSH 终端。"),
    "HorizonCamera": ("原生相机应用", "HorizonCamera 是开源原生 Swift 相机应用。"),
    "TrueCamera": ("原生相机应用", "TrueCamera 是开源原生 iPhone 相机应用。"),
    "Swift Radio": ("网络电台播放器", "Swift Radio 是开源网络电台播放器，支持 CarPlay。"),
    "Moonfin": ("Jellyfin/Emby/Plex客户端", "Moonfin 是开源媒体客户端，连接自有 Jellyfin、Emby 或 Plex 服务器看片。"),
    "LogForge": ("ProRes Log转换工具", "LogForge 是开源视频工具，把 HLG ProRes 转成 Apple Log 方便调色，适用 iOS 26+。"),
    "Novelia": ("轻小说阅读客户端", "Novelia 是开源轻小说客户端，浏览、下载和阅读 Novelia 文库。"),
    "Swipterm": ("终端与容器环境", "Swipterm 是开源 iOS 终端应用，带容器环境可跑 Linux 发行版。"),
    "Newtube": ("隐私友好的YouTube客户端", "Newtube 是开源 YouTube 第三方客户端，订阅与历史只存本地。"),
    "OneXray": ("Xray代理客户端", "OneXray 是开源 Xray 内核代理客户端，需自备节点配置。"),
    "Solstice": ("F-Chat聊天客户端", "Solstice 是开源 F-Chat 第三方聊天客户端。"),
    "Sweet Lyrics": ("Spotify逐字歌词", "Sweet Lyrics 是开源歌词应用，为 Spotify 正在播放的歌曲显示逐字歌词。"),
    "Sonara": ("音乐播放器", "Sonara 是开源音乐应用，聚合 SoundCloud 与 YouTube 音乐并带同步歌词。"),
    "NepTune": ("YouTube Music客户端", "NepTune 是开源 YouTube Music 第三方播放器。"),
    "SwiftPili": ("哔哩哔哩第三方客户端", "SwiftPili 是开源哔哩哔哩第三方客户端。"),
    "文析助手": ("网盘聚合管理", "文析助手是开源网盘聚合工具，解析、搜索、传输和播放网盘文件。"),
    "GlassForSlabs": ("直板也要玻璃 · 液态玻璃效果工具", "直板也要玻璃（GlassForSlabs）是开源液态玻璃视觉效果工具，适用 iOS 26+ 系统。"),
    "XeniOS": ("Xbox 360模拟器移植", "XeniOS 是开源 Xbox 360 模拟器 iOS 移植，需自备正版游戏文件。"),
    "PortQuarry": ("ARMv7解释器", "PortQuarry 是开源 ARMv7 解释器工具。"),
    "AnymeX": ("动漫漫画追踪", "AnymeX 是开源动漫/漫画追踪与观看应用。"),
    "Flake": ("壁纸应用器", "Flake 是开源壁纸工具，用于应用壁纸。"),
    "Sphere": ("局域网代理面板", "Sphere 是开源局域网代理管理面板。"),
    "iTransmission": ("BT下载客户端", "iTransmission 是开源 BitTorrent 下载客户端。"),
    "PPSign": ("本机签名工具", "PPSign 是开源本机签名工具，用自己的证书或 Apple ID 签名 IPA。"),
    "Session": ("去中心化加密聊天", "Session 是开源去中心化加密即时通讯应用，洋葱路由保护隐私。"),
    "Jellify": ("Jellyfin音乐客户端", "Jellify 是开源 Jellyfin 音乐播放客户端。"),
    "Robrix": ("Matrix聊天客户端", "Robrix 是开源 Matrix 聊天客户端，Rust 编写。"),
    "Yaabsa": ("Audiobookshelf客户端", "Yaabsa 是开源有声书客户端，连接自有 Audiobookshelf 服务器。"),
    "NeoBili": ("哔哩哔哩第三方客户端", "NeoBili 是开源 SwiftUI 哔哩哔哩第三方客户端。"),
    "Nyora": ("漫画阅读器", "Nyora 是开源漫画阅读器，基于 Aidoku。"),
    "Navic": ("Navidrome音乐客户端", "Navic 是开源自托管音乐服务器客户端。"),
    "Veeb": ("PS Vita模拟器", "Veeb 是开源实验性 PS Vita 模拟器，需自备正版游戏文件。"),
    "MeloCafe": ("Wii U模拟器", "MeloCafe 是开源 Wii U 模拟器，需自备正版游戏文件。"),
    "Geode": ("几何冲刺模组启动器", "Geode 是开源 Geometry Dash 模组安装与启动工具，需正版游戏。"),
    "C64 Commander": ("C64远程控制", "C64 Commander 是开源 Commodore 64 设备远程控制应用。"),
    "Harbour": ("Docker管理应用", "Harbour 是开源 Docker/Portainer 管理应用。"),
    "UniSSH": ("SSH客户端", "UniSSH 是开源跨平台 SSH 客户端，加密同步保险库。"),
    "gterm": ("终端应用", "gterm 是开源 iOS 终端应用，支持 SSH。"),
    "BlueWallet": ("比特币钱包", "BlueWallet 是开源比特币钱包。"),
    "Chatsen": ("Twitch聊天应用", "Chatsen 是开源跨平台 Twitch 聊天应用。"),
    "Cosmos Music Player": ("本地音乐播放器", "Cosmos Music Player 是开源本地音乐播放器。"),
    "Eclipse": ("多媒体内容中心", "Eclipse 是开源媒体中心，管理动漫、影视、漫画与小说。"),
    "Hanami": ("漫画阅读应用", "Hanami 是开源漫画阅读与收藏应用。"),
    "JellyBook": ("Jellyfin图书阅读", "JellyBook 是开源阅读应用，读 Jellyfin 里的图书与漫画。"),
    "Otraku": ("AniList客户端", "Otraku 是开源 AniList 非官方客户端。"),
    "Synkplay": ("同步观影应用", "Synkplay 是开源 Syncplay 客户端，多人同步播放视频。"),
    "qBitController": ("qBittorrent遥控", "qBitController 是开源 qBittorrent 远程控制应用。"),
    "PikaTorrent": ("BT下载与串流", "PikaTorrent 是开源种子下载与串流应用。"),
    "AnimeGen": ("动漫图片应用", "AnimeGen 是开源动漫图片浏览应用。"),
    "弦外 Overtone": ("音乐播放器", "弦外 Overtone 是开源音乐播放器，重新设计音乐库与播放界面。"),
    "NoOdyssey": ("NodeSeek客户端", "NoOdyssey 是开源 NodeSeek 非官方客户端。"),
    "Piko": ("PikPak客户端", "Piko 是开源 PikPak 网盘客户端。"),
    "Ferrite": ("媒体搜索引擎", "Ferrite 是开源媒体搜索应用，支持 debrid 服务。"),
    "GearGlimpseRevolution": ("FRC增强现实工具", "GearGlimpseRevolution 是开源 FRC 机器人竞赛 AR 工具。"),
    "KittenTTS": ("本地文字转语音", "KittenTTS 是开源离线文字转语音应用，模型下载后可在 iPhone/iPad 本地合成语音。"),
    "BetterAttend": ("Hack Club签到客户端", "BetterAttend 是开源 Hack Club Attend 原生客户端，离线优先。"),
    "Violetta": ("Violet漫画服务器客户端", "Violetta 是开源 iOS 客户端，连接自有 Violet 漫画服务器阅读。"),
    "Seanime": ("Seanime媒体服务器客户端", "Seanime Tenji 是开源客户端，连接自有 Seanime 服务器看番，支持离线。"),
    "Kryptos": ("聊天加密键盘", "Kryptos 是开源加密工具，在任意聊天软件里用键盘加密、屏幕解密，Signal协议离线运行。"),
    "Meowstache": ("猫砂盆控制应用", "Meowstache 是开源 Litter-Robot 4 控制应用，数据留在自己手里。"),
    "Masterpiece": ("管风琴采样播放器", "Masterpiece 是开源管风琴采样播放器，兼容 Hauptwerk 等音色库。"),
    "Notes:": ("带Git同步的笔记", "Notes: 是开源笔记应用，Apple Notes 风格界面加 GitHub 版本同步。"),
    "Dungeon Master Tool": ("桌游主持工具", "Dungeon Master Tool 是开源跑团主持工具，多平台可用。"),
    "Suwatte": ("多源漫画阅读器", "Suwatte 是开源一体化漫画阅读器，支持多个内容源。"),
    "Arrmate": ("Radarr/Sonarr伴侣", "Arrmate 是开源伴侣应用，管理自有 Radarr 与 Sonarr 实例。"),
    "Screen Remote": ("安卓远程控制", "Screen Remote 是开源 scrcpy 移动移植，远程控制安卓设备。"),
    "Tethercam": ("手机当电脑摄像头", "Tethercam 是开源工具，USB 连接把 iPhone 当 Windows 高清摄像头。"),
    "Scripta": ("本地Markdown笔记", "Scripta 是开源本地优先 Markdown 笔记应用。"),
    "Ampersand": ("健康记录应用", "Ampersand 是开源健康记录应用。"),
    "Decantra": ("瓶子分类益智游戏", "Decantra 是开源瓶子分类益智游戏。"),
    "Sonar": ("原生音乐播放器", "Sonar 是开源原生音乐播放器，支持 iOS/macOS/Android。"),
    "Skein": ("BT下载客户端", "Skein 是开源 SwiftUI BitTorrent 下载客户端。"),
    "ramus": ("Plex音乐客户端", "ramus 是开源 Plex 音乐客户端，按流派层级浏览。"),
    "Omni for pyLoad": ("pyLoad下载管理", "Omni 是开源应用，管理自有 pyLoad 下载实例。"),
    "Maestro Mobile": ("AI会话跟随应用", "Maestro Mobile 是开源应用，手机上跟随 Pi 会话推进工作。"),
    "Aventuras": ("AI文字冒险前端", "Aventuras 是开源大模型文字冒险游戏前端。"),
    "LensLink": ("OBS手机摄像头", "LensLink 是开源工具，把 iOS 相机通过 Wi-Fi/USB 接入 OBS Studio。"),
    "Scyphomote": ("Jellyfin遥控器", "Scyphomote 是开源 Jellyfin 远程控制应用。"),
    "StikPair": ("配对文件生成工具", "StikPair 是开源 SwiftUI 工具，在设备上生成配对文件。"),
    "Nightfall Sleep": ("助眠白噪音应用", "Nightfall Sleep 是开源助眠应用，白噪音与自然声音。"),
    "OpenAgentd": ("本地编程智能体", "OpenAgentd 是开源本地编程智能体应用，可查看每步工具调用。"),
    "Offdesk": ("自托管AI团队", "Offdesk 是开源自托管工具，在自己电脑上运行 AI 智能体团队。"),
    "Voxline": ("字幕转录翻译工具", "Voxline 是开源字幕转录、翻译与校对工具。"),
    "LatentJam": ("本地音乐播放器", "LatentJam 是开源本地音乐播放器，理解你的曲库风格。"),
    "Kant": ("端到端加密聊天", "Kant 是开源端到端加密即时通讯，无需手机号。"),
    "An1me Tracker": ("追番进度记录", "An1me Tracker 是开源追番工具，记住看到第几集。"),
    "Torrent Control": ("种子链接转发扩展", "Torrent Control 是开源 Safari 扩展，把种子/磁力链接发到自有下载服务器。"),
    "CamGrid": ("摄像头监控墙", "CamGrid 是开源摄像头监控墙应用，支持 go2rtc。"),
    "AniHyou": ("AniList客户端", "AniHyou 是开源 AniList 非官方客户端。"),
    "gase": ("世嘉MD模拟器", "gase 是开源 Sega Mega Drive/Genesis 模拟器，需自备正版游戏文件。"),
    "Lantern": ("开源VPN应用", "Lantern 是开源 VPN 应用，注重速度与隐私。"),
    "BrownBear": ("支持用户脚本的浏览器", "BrownBear 是开源 iOS 浏览器，支持 ScriptCat 级用户脚本。"),
    "Gevun": ("Navidrome音乐客户端", "Gevun 是开源 Navidrome 自托管音乐客户端。"),
    "Seekarr": ("媒体栈管理应用", "Seekarr 是开源应用，管理自托管媒体服务栈。"),
    "VNDS": ("视觉小说播放器", "VNDS 是开源 iOS 视觉小说播放器。"),
    "Velunivo": ("电动车导航应用", "Velunivo 是开源电动滑板车/电动车导航与速度应用。"),
    "Monolith": ("离线音乐播放器", "Monolith 是开源离线优先本地音乐播放器。"),
    "Dream Catcher": ("鼾声记录应用", "Dream Catcher 是开源免费鼾声追踪应用，注重隐私。"),
    "Paper Comic": ("漫画阅读器", "Paper Comic 是开源专注阅读的 iOS 漫画阅读器。"),
    "ATBA": ("TorBox客户端", "ATBA 是开源跨平台 TorBox 客户端，支持串流。"),
    "IKEMEN Go": ("格斗游戏引擎", "IKEMEN Go 是开源 M.U.G.E.N. 格斗引擎 iOS 移植。"),
    "Anker": ("德语间隔记忆卡", "Anker 是开源间隔重复闪卡应用，专为学德语。"),
    "LecCheck": ("课程出勤记录", "LecCheck 是开源课程/实验出勤记录应用，离线优先。"),
    "DreamPlayer": ("跨平台视频播放器", "DreamPlayer 是开源跨平台视频播放器。"),
    "Modu": ("电子书PDF阅读器", "Modu 是开源跨平台电子书与 PDF 阅读器。"),
    "nori": ("音乐播放器", "nori 是开源音乐播放器，播本地文件或 Navidrome/Subsonic 服务器。"),
    "SwiftyBox": ("catbox上传客户端", "SwiftyBox 是开源 catbox.moe 文件上传客户端。"),
    "Rust DICOM Station": ("医学影像查看器", "Rust DICOM Station 是开源医学影像 DICOM 查看工具。"),
    "Flux": ("电脑手机互联应用", "Flux 是开源应用，连接 Omarchy 电脑与手机，同步文件剪贴板通知。"),
    "CrisperWeaver": ("设备端语音识别合成", "CrisperWeaver 是开源设备端语音识别加文字转语音工具。"),
    "Kavi": ("离线闪卡应用", "Kavi 是开源原生离线闪卡学习应用。"),
    "Syncara": ("歌单同步应用", "Syncara 是开源歌单同步应用，离线也能带走歌单。"),
    "Shefu": ("离线菜谱管理", "Shefu 是开源离线菜谱管理应用。"),
    "Riffhouse": ("音乐串流客户端", "Riffhouse 是开源轻量跨平台音乐串流客户端。"),
    "Ito": ("漫画动漫小说阅读器", "Ito 是开源漫画、动漫与小说阅读应用。"),
    "Linkwarden": ("自托管书签管理", "Linkwarden 是开源自托管书签管理器客户端，收藏标注网页。"),
    "Concat": ("开源视频剪辑应用", "Concat 是开源视频剪辑应用，CapCut 替代品。"),
    "Foxlations": ("漫画小说阅读器", "Foxlations 是开源漫画、小说与视频阅读应用。"),
    "Pomly": ("番茄专注计时器", "Pomly 是开源免费番茄钟专注计时应用。"),
    "Cuda": ("液态玻璃音乐播放器", "Cuda 是开源音乐播放器，液态玻璃风格界面。"),
    "Airclone": ("多网盘文件管理", "Airclone 是开源多云盘文件管理器。"),
    "OwLens": ("RAW电影相机", "OwLens 是开源原生电影相机，拍摄 Bayer RAW 照片。"),
    "Surge XT": ("开源合成器", "Surge XT 是开源合成器 iOS 移植。"),
    "Reverse Panels": ("漫画阅读器", "Reverse Panels 是开源原生 iPhone/iPad 漫画阅读器。"),
    "Spor": ("丹麦公共交通应用", "Spor 是开源丹麦公共交通出行应用。"),
    "GitWriter": ("Git同步Markdown笔记", "GitWriter 是开源极简 Markdown 笔记应用，Git 同步。"),
    "DSH Tether": ("DeepSeek Harness远程端", "DSH Tether 是开源远程访问应用，手机连接 DeepSeek Harness。"),
    "LANreader": ("LANraragi漫画阅读器", "LANreader 是开源 LANraragi 自托管漫画阅读器。"),
    "NOOP": ("WHOOP离线伴侣", "NOOP 是开源 WHOOP 手环离线伴侣应用，数据本地保存。"),
    "LFssh": ("SSH终端文件管理", "LFssh 是开源 SSH 终端与 SFTP 文件管理器。"),
    "Ozen": ("实时字幕应用", "Ozen 是开源免费实时字幕应用，服务听障人群。"),
    "Air": ("Minecraft Java启动器", "Air 是开源 iOS Minecraft Java 版启动器，基于 Amethyst 重制，需正版账号。"),
    "AirDash": ("AirVPN仪表盘", "AirDash 是开源 AirVPN 非官方仪表盘应用。"),
    "Chromasmith": ("离线胶片照片编辑", "Chromasmith 是开源离线照片编辑器，133 种胶片风格。"),
    "PicStrip": ("照片EXIF清除工具", "PicStrip 是开源工具，查看并清除照片 EXIF 隐私信息。"),
    "Naviamp": ("多端音乐播放器", "Naviamp 是开源多端音乐播放应用。"),
    "Namma Wallet": ("开源钱包应用", "Namma Wallet 是开源 Flutter 钱包管理应用。"),
    "Yet Another LuCI App": ("OpenWrt管理应用", "Yet Another LuCI App 是开源 OpenWrt LuCI 管理应用。"),
    "atolla": ("Jellyfin音乐播放器", "atolla 是开源 Jellyfin 音乐播放器，支持离线。"),
    "Phoebe": ("Plex/Jellyfin音乐播放器", "Phoebe 是开源音乐播放器，连接 Plex/Jellyfin/Emby。"),
    "freepiv": ("Pixiv第三方客户端", "freepiv 是开源跨平台 Pixiv 第三方客户端。"),
    "mLabeler": ("歌声标注编辑器", "mLabeler 是开源歌声标注编辑器，编辑音素音符音高。"),
    "Cupola": ("自托管媒体栈管理", "Cupola 是开源自托管媒体栈管理应用，整合 Seerr/Radarr/Sonarr 等。"),
    "Orfeo": ("Navidrome音乐客户端", "Orfeo 是开源原生音乐应用，Navidrome 客户端加串流。"),
    "LastStats": ("听歌统计应用", "LastStats 是开源 Last.fm/ListenBrainz 听歌统计与回顾应用。"),
    "PicGuard Pro": ("照片签名保护工具", "PicGuard 是开源照片签名保护工具。"),
}
# 无官方源、逐个核实过的开源应用种子（版本由下方 GitHub release 检查自动更新）
EXTRA_APPS = [{
    "name": "T-Box", "bundleIdentifier": "io.github.maniac75.tbox",
    "developerName": "maniac75", "subtitle": ZH_INTRO["T-Box"][0],
    "localizedDescription": ZH_INTRO["T-Box"][1],
    "iconURL": "https://github.com/maniac75.png", "tintColor": "#0A84FF",
    "category": "utilities",
    "versions": [{"version": "1.0.1", "date": "2026-12-24T21:17:21Z",
                  "downloadURL": "https://github.com/maniac75/t-box-for-torbox/releases/download/v1.0.1/T-Box-1.0.1.ipa",
                  "size": 3101157, "minOSVersion": "17.0"}],
}]
EXTRA_APPS += [{'name': 'Koda', 'bundleIdentifier': 'ivors.Koda', 'developerName': 'Ivorisnoob', 'subtitle': 'YouTube Music客户端', 'localizedDescription': 'Koda 是开源 YouTube Music 第三方客户端。', 'iconURL': 'https://github.com/Ivorisnoob.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.5', 'date': '2026-12-20T16:09:03Z', 'downloadURL': 'https://github.com/Ivorisnoob/iKoda/releases/download/v0.5/Koda.ipa', 'size': 21430541, 'minOSVersion': '26.0'}]}, {'name': 'Musike', 'bundleIdentifier': 'app.musike.ios', 'developerName': 'Ernani1234', 'subtitle': '音乐播放器', 'localizedDescription': 'Musike 是开源音乐播放应用。', 'iconURL': 'https://github.com/Ernani1234.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.6.0', 'date': '2026-12-02T22:57:49Z', 'downloadURL': 'https://github.com/Ernani1234/musike/releases/download/v1.6.0/Musike-Setup-1.6.0-iOS.ipa', 'size': 1131310, 'minOSVersion': '15.0'}]}, {'name': 'Pawse', 'bundleIdentifier': 'com.thenetaji.pawse', 'developerName': 'thenetaji', 'subtitle': '音乐播放器', 'localizedDescription': 'Pawse 是开源音乐播放应用。', 'iconURL': 'https://github.com/thenetaji.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.18.4', 'date': '2026-12-24T08:16:06Z', 'downloadURL': 'https://github.com/thenetaji/pawse-music/releases/download/v1.18.4/Pawse.ipa', 'size': 26944587, 'minOSVersion': '16.4'}]}, {'name': 'AyushMuzic', 'bundleIdentifier': 'com.ayush.muzic', 'developerName': 'jaatayushh', 'subtitle': '音乐播放器', 'localizedDescription': 'AyushMuzic 是开源音乐播放应用。', 'iconURL': 'https://github.com/jaatayushh.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '2.8.0', 'date': '2026-12-13T19:56:29Z', 'downloadURL': 'https://github.com/jaatayushh/ayushmuzic/releases/download/v2.8.0/AyushMuzic-v2.8.0.ipa', 'size': 33975276, 'minOSVersion': '16.0'}]}, {'name': 'OpenPlay', 'bundleIdentifier': 'com.openplay.mobile.openplayMobile', 'developerName': 'sakthiispeaks', 'subtitle': '本地媒体播放器', 'localizedDescription': 'OpenPlay 是开源本地媒体播放器。', 'iconURL': 'https://github.com/sakthiispeaks.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.1.0', 'date': '2026-12-21T09:15:23Z', 'downloadURL': 'https://github.com/sakthiispeaks/openplay/releases/download/mobile-v1.1.0/OpenPlay-Mobile-iOS-unsigned.ipa', 'size': 15448730, 'minOSVersion': '15.0'}]}, {'name': 'Limusic', 'bundleIdentifier': 'com.simohypers.limusic', 'developerName': 'exlgame', 'subtitle': '音乐播放器', 'localizedDescription': 'Limusic 是开源音乐播放应用。', 'iconURL': 'https://github.com/exlgame.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.3.1', 'date': '2026-12-24T20:08:44Z', 'downloadURL': 'https://github.com/exlgame/limusic-ios/releases/download/v0.3.1/Limusic-unsigned.ipa', 'size': 31406007, 'minOSVersion': '16.0'}]}, {'name': 'mixmusic', 'bundleIdentifier': 'app.mixmusic.desktop', 'developerName': 'fzn0x', 'subtitle': '音乐播放器', 'localizedDescription': 'mixmusic 是开源音乐播放应用。', 'iconURL': 'https://github.com/fzn0x.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.5.15', 'date': '2026-12-24T11:20:16Z', 'downloadURL': 'https://github.com/fzn0x/mixmusic/releases/download/v0.5.15/mixmusic-0.5.15-ios.ipa', 'size': 34537557, 'minOSVersion': '17.0'}]}, {'name': 'OpenSpot', 'bundleIdentifier': 'com.devx.openspot', 'developerName': 'BlackHatDevX', 'subtitle': '音乐播放器', 'localizedDescription': 'OpenSpot 是开源音乐播放应用。', 'iconURL': 'https://github.com/BlackHatDevX.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '3.1.5', 'date': '2026-06-02T19:35:09Z', 'downloadURL': 'https://github.com/BlackHatDevX/openspot-music-app/releases/download/v3.1.5/OpenSpot-3.1.5-release.ipa', 'size': 10881816, 'minOSVersion': '15.1'}]}, {'name': 'Melarka', 'bundleIdentifier': 'io.github.aaronsuns.melarka', 'developerName': 'aaronsuns', 'subtitle': '自托管音乐客户端', 'localizedDescription': 'Melarka 是开源自托管音乐服务器客户端。', 'iconURL': 'https://github.com/aaronsuns.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.2.35', 'date': '2026-12-19T22:19:56Z', 'downloadURL': 'https://github.com/aaronsuns/melarka/releases/download/v0.2.35/Melarka-0.2.35.ipa', 'size': 563005, 'minOSVersion': '17.0'}]}, {'name': 'Swimble', 'bundleIdentifier': 'com.swimble.Swimble.mobile', 'developerName': 'jurek-zsl', 'subtitle': 'Mumble语音客户端', 'localizedDescription': 'Swimble 是开源 Mumble 语音聊天客户端。', 'iconURL': 'https://github.com/jurek-zsl.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.8.0', 'date': '2026-12-24T16:43:34Z', 'downloadURL': 'https://github.com/jurek-zsl/Swimble/releases/download/v1.8.0/Swimble-1.8.0-ios-unsigned.ipa', 'size': 10785930, 'minOSVersion': '26.0'}]}, {'name': 'YatseRemote', 'bundleIdentifier': 'com.bpawnzz.yatseremote', 'developerName': 'bpawnzZ', 'subtitle': 'Kodi遥控器', 'localizedDescription': 'YatseRemote 是开源 Kodi 远程控制应用。', 'iconURL': 'https://github.com/bpawnzZ.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.0.0', 'date': '2026-12-17T15:53:39Z', 'downloadURL': 'https://github.com/bpawnzZ/yatse-ios/releases/download/build-98/YatseRemote-unsigned.ipa', 'size': 3525639, 'minOSVersion': '15.0'}]}, {'name': 'GlassSlate', 'bundleIdentifier': 'com.glassslate.app.dev', 'developerName': 'HongHuo0728', 'subtitle': '场记板工具', 'localizedDescription': 'GlassSlate 是开源影视场记板工具。', 'iconURL': 'https://github.com/HongHuo0728.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.0.1', 'date': '2026-10-31T20:57:07Z', 'downloadURL': 'https://github.com/HongHuo0728/GlassSlate/releases/download/v1.0.1/GlassSlate-1.0.1-build5-unsigned.ipa', 'size': 3141571, 'minOSVersion': '26.0'}]}, {'name': 'Apparition', 'bundleIdentifier': 'com.illixion.apparition', 'developerName': 'illixion', 'subtitle': '设备端侧载工具', 'localizedDescription': 'Apparition 是开源设备端侧载工具。', 'iconURL': 'https://github.com/illixion.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.2.3', 'date': '2026-12-05T08:09:08Z', 'downloadURL': 'https://github.com/illixion/Apparition/releases/download/v1.2.3/Apparition-1.2.3-iOS.ipa', 'size': 15653321, 'minOSVersion': '17.4'}]}, {'name': 'BlockADS', 'bundleIdentifier': 'vn.blockads.ios', 'developerName': 'zheedevVn', 'subtitle': '广告拦截工具', 'localizedDescription': 'BlockADS 是开源 Safari 广告拦截与 DNS 工具。', 'iconURL': 'https://github.com/zheedevVn.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '4.5.26', 'date': '2026-12-09T06:11:03Z', 'downloadURL': 'https://github.com/zheedevVn/BlockADS/releases/download/latest/BlockADS.ipa', 'size': 37600983, 'minOSVersion': '15.0'}]}]
# wloc 虚拟定位：同一 bundleId 两个系统版本，必须并存、分别下载。
EXTRA_APPS += [{'name': 'Venera', 'bundleIdentifier': 'io.github.haukuen.venera', 'developerName': 'haukuen', 'subtitle': '多图源漫画阅读器', 'localizedDescription': 'Venera 是开源多图源漫画阅读器，支持图源扩展、收藏、历史与 WebDAV 同步。', 'iconURL': 'https://raw.githubusercontent.com/haukuen/venera/main/ios/Runner/Assets.xcassets/AppIcon.appiconset/AppIcon~ios-marketing.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.17.2', 'date': '2026-12-13T00:00:00Z', 'downloadURL': 'https://github.com/haukuen/venera/releases/download/v1.17.2/venera-ios-1.17.2%2B213.ipa', 'size': 16342332, 'minOSVersion': '14.0'}]}, {'name': 'Zeus', 'bundleIdentifier': 'com.zeusln.zeus', 'developerName': 'ZeusLN', 'subtitle': '比特币闪电网络钱包', 'localizedDescription': 'Zeus 是开源比特币闪电网络钱包，可连接自有节点收发闪电支付。', 'iconURL': 'https://github.com/ZeusLN.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '13.2.3', 'date': '2026-10-12T00:00:00Z', 'downloadURL': 'https://github.com/ZeusLN/zeus/releases/download/v13.2.3/zeus-v13.2.3.ipa', 'size': 79812840, 'minOSVersion': '15.1'}]}, {'name': 'Monal', 'bundleIdentifier': 'G7YU7X7KRJ.SworIM', 'developerName': 'monal-im', 'subtitle': 'XMPP即时通讯客户端', 'localizedDescription': 'Monal 是开源 XMPP 聊天客户端，支持多账号与端到端加密。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/G7YU7X7KRJ.SworIM.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': 'Build_iOS_1102', 'date': '2026-10-26T12:29:56Z', 'downloadURL': 'https://github.com/monal-im/Monal/releases/download/Build_iOS_1102/Monal.ipa', 'size': 39970806, 'minOSVersion': '14.0'}]}, {'name': 'CrossDesk Mobile', 'bundleIdentifier': 'cn.crossdesk.mobile.ios', 'developerName': 'DDSRem-Dev', 'subtitle': '远程桌面与终端', 'localizedDescription': 'CrossDesk Mobile 是开源远程桌面应用，支持 P2P 与 SSH 终端。', 'iconURL': 'https://raw.githubusercontent.com/DDSRem-Dev/crossdesk-mobile/main/apps/ios/CrossDeskMobile/Assets.xcassets/AppIcon.appiconset/CrossDeskAppIcon-1024.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.7.13', 'date': '2026-12-23T22:10:00Z', 'downloadURL': 'https://github.com/DDSRem-Dev/crossdesk-mobile/releases/download/v1.7.13.9/crossdesk-mobile-ios-arm64-unsigned-v1.7.13-9-20261224.ipa', 'size': 13623857, 'minOSVersion': '16.0'}]}, {'name': 'HorizonCamera', 'bundleIdentifier': 'app.eyad.HorizonCamera', 'developerName': 'Eabusham2', 'subtitle': '原生相机应用', 'localizedDescription': 'HorizonCamera 是开源原生 Swift 相机应用。', 'iconURL': 'https://raw.githubusercontent.com/Eabusham2/HorizonCamera/main/App/Assets.xcassets/AppIcon.appiconset/AppIcon.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.0.0', 'date': '2026-11-12T17:59:27Z', 'downloadURL': 'https://github.com/Eabusham2/HorizonCamera/releases/download/build-62-275dacd7/HorizonCamera-unsigned.ipa', 'size': 897791, 'minOSVersion': '17.0'}]}, {'name': 'TrueCamera', 'bundleIdentifier': 'app.eyad.TrueCamera', 'developerName': 'Eabusham2', 'subtitle': '原生相机应用', 'localizedDescription': 'TrueCamera 是开源原生 iPhone 相机应用。', 'iconURL': 'https://raw.githubusercontent.com/Eabusham2/TrueCamera/main/App/Assets.xcassets/AppIcon.appiconset/AppIcon.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.1.0', 'date': '2026-11-12T18:13:24Z', 'downloadURL': 'https://github.com/Eabusham2/TrueCamera/releases/download/build-11-5fae68f1/TrueCamera-unsigned.ipa', 'size': 1050167, 'minOSVersion': '17.0'}]}, {'name': 'Swift Radio', 'bundleIdentifier': 'com.matthewfecher.SwiftRadio', 'developerName': 'analogcode', 'subtitle': '网络电台播放器', 'localizedDescription': 'Swift Radio 是开源网络电台播放器，支持 CarPlay。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/com.matthewfecher.SwiftRadio.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '4.1.0', 'date': '2026-12-21T18:27:46Z', 'downloadURL': 'https://github.com/analogcode/Swift-Radio-Pro/releases/download/v4.1.0/swift-radio-v4.1.0-unsigned.ipa', 'size': 6620881, 'minOSVersion': '17.0'}]}, {'name': 'Moonfin', 'bundleIdentifier': 'org.moonfin.app', 'developerName': 'Moonfin-Client', 'subtitle': 'Jellyfin/Emby/Plex客户端', 'localizedDescription': 'Moonfin 是开源媒体客户端，连接自有 Jellyfin、Emby 或 Plex 服务器看片。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/org.moonfin.app.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '3.2.0', 'date': '2026-12-17T19:45:42Z', 'downloadURL': 'https://github.com/Moonfin-Client/Moonfin-Core/releases/download/3.2.0/Moonfin_iOS_v3.2.0.ipa', 'size': 73230892, 'minOSVersion': '18.0'}]}, {'name': 'LogForge', 'bundleIdentifier': 'Shizhihe.LogForge-For-iPhone', 'developerName': 'HongHuo0728', 'subtitle': 'ProRes Log转换工具', 'localizedDescription': 'LogForge 是开源视频工具，把 HLG ProRes 转成 Apple Log 方便调色，适用 iOS 26+。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/Shizhihe.LogForge-For-iPhone.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.3.3', 'date': '2026-11-08T19:46:51Z', 'downloadURL': 'https://github.com/HongHuo0728/LogForge/releases/download/v1.3.3/LogForge-1.3.2-iOS-261023A-unsigned.ipa', 'size': 7395016, 'minOSVersion': '26.0'}]}, {'name': 'Novelia', 'bundleIdentifier': 'cc.novelia.ios.port', 'developerName': 'Guanine000', 'subtitle': '轻小说阅读客户端', 'localizedDescription': 'Novelia 是开源轻小说客户端，浏览、下载和阅读 Novelia 文库。', 'iconURL': 'https://github.com/Guanine000.png?size=256', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.7.2', 'date': '2026-12-13T14:11:45Z', 'downloadURL': 'https://github.com/Guanine000/novelia-swift/releases/download/v1.7.2-rc.1/novelia-1.7.2-build259-unsigned.ipa', 'size': 16657819, 'minOSVersion': '15.0'}]}, {'name': 'Swipterm', 'bundleIdentifier': 'io.nekohasekai.swipterm', 'developerName': 'swipt-automation', 'subtitle': '终端与容器环境', 'localizedDescription': 'Swipterm 是开源 iOS 终端应用，带容器环境可跑 Linux 发行版。', 'iconURL': 'https://github.com/swipt-automation/Swipterm/releases/download/v0.1.1/icon.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.1.1', 'date': '2026-12-04T00:00:00Z', 'downloadURL': 'https://github.com/swipt-automation/Swipterm/releases/download/v0.1.1/Swipterm.ipa', 'size': 27280850, 'minOSVersion': '15.0'}]}, {'name': 'Newtube', 'bundleIdentifier': 'gitlab.httpanimations.newtube', 'developerName': 'justacalico', 'subtitle': '隐私友好的YouTube客户端', 'localizedDescription': 'Newtube 是开源 YouTube 第三方客户端，订阅与历史只存本地。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/gitlab.httpanimations.newtube.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.31.1', 'date': '2026-12-18T05:27:03Z', 'downloadURL': 'https://github.com/justacalico/newtube/releases/download/v0.31.1/newtube-0.31.1-ios.ipa', 'size': 16372183, 'minOSVersion': '15.0'}]}, {'name': 'OneXray', 'bundleIdentifier': 'net.yuandev.onexray', 'developerName': 'YuanDevTeam', 'subtitle': 'Xray代理客户端', 'localizedDescription': 'OneXray 是开源 Xray 内核代理客户端，需自备节点配置。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/net.yuandev.onexray.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '26.12.4', 'date': '2026-12-23T09:58:31Z', 'downloadURL': 'https://github.com/YuanDevTeam/OneXray/releases/download/v26.12.4/OneXray-ios.ipa', 'size': 93104471, 'minOSVersion': '16.0'}]}, {'name': 'Solstice', 'bundleIdentifier': 'net.flist.solstice', 'developerName': 'Fchat-Horizon', 'subtitle': 'F-Chat聊天客户端', 'localizedDescription': 'Solstice 是开源 F-Chat 第三方聊天客户端。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/net.flist.solstice.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '2026.12.0', 'date': '2026-12-14T22:58:01Z', 'downloadURL': 'https://github.com/Fchat-Horizon/Solstice/releases/download/v2026.12.0/Solstice-2026.12.0.ipa', 'size': 18080691, 'minOSVersion': '15.0'}]}, {'name': 'Sweet Lyrics', 'bundleIdentifier': 'com.spicylyrics.unofficial.ios', 'developerName': 'Sppqq', 'subtitle': 'Spotify逐字歌词', 'localizedDescription': 'Sweet Lyrics 是开源歌词应用，为 Spotify 正在播放的歌曲显示逐字歌词。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/com.spicylyrics.unofficial.ios.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '0.6.9', 'date': '2026-12-06T10:09:45Z', 'downloadURL': 'https://github.com/Sppqq/sweet-lyrics-ios/releases/download/v0.6.9/SpicyLyrics-0.6.9-unsigned.ipa', 'size': 3826416, 'minOSVersion': '17.0'}]}, {'name': 'Sonara', 'bundleIdentifier': 'app.sonara.music', 'developerName': 'Artyom151', 'subtitle': '音乐播放器', 'localizedDescription': 'Sonara 是开源音乐应用，聚合 SoundCloud 与 YouTube 音乐并带同步歌词。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/app.sonara.music.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '2.0.2', 'date': '2026-11-28T05:56:55Z', 'downloadURL': 'https://github.com/Artyom151/sonara/releases/download/v2.0.2/Sonara-2.0.2-ios-unsigned.ipa', 'size': 1644525, 'minOSVersion': '15.0'}]}, {'name': 'NepTune', 'bundleIdentifier': 'com.opentune.ios', 'developerName': 'justshivv', 'subtitle': 'YouTube Music客户端', 'localizedDescription': 'NepTune 是开源 YouTube Music 第三方播放器。', 'iconURL': 'https://cdn.jsdelivr.net/gh/RipeStore/altmaker@main/icons/com.opentune.ios.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.2.0', 'date': '2026-12-09T06:16:10Z', 'downloadURL': 'https://github.com/justshivv/Opentune/releases/download/v1.2.0/NepTune-iOS-v1.2.0-unsigned.ipa', 'size': 1289204, 'minOSVersion': '16.0'}]}, {'name': 'SwiftPili', 'bundleIdentifier': 'com.swiftpili.app', 'developerName': 'haikiseven', 'subtitle': '哔哩哔哩第三方客户端', 'localizedDescription': 'SwiftPili 是开源哔哩哔哩第三方客户端。', 'iconURL': 'https://raw.githubusercontent.com/haikiseven/SwiftPili/main/docs/images/app-icon.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '1.1.0', 'date': '2026-12-24T19:53:47Z', 'downloadURL': 'https://github.com/haikiseven/SwiftPili/releases/download/v1.1.0-rc4/SwiftPili-v1.1.0-rc4.ipa', 'size': 71287794, 'minOSVersion': '18.0'}]}, {'name': '文析助手', 'bundleIdentifier': 'com.asterlink.app', 'developerName': 'z7786', 'subtitle': '网盘聚合管理', 'localizedDescription': '文析助手是开源网盘聚合工具，解析、搜索、传输和播放网盘文件。', 'iconURL': 'https://raw.githubusercontent.com/z7786/wenxi/v2.6.0%2B260/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024%401x.png', 'tintColor': '#0A84FF', 'category': 'utilities', 'versions': [{'version': '2.6.0', 'date': '2026-12-05T00:00:00Z', 'downloadURL': 'https://github.com/z7786/wenxi/releases/download/v2.6.0%2B260/asterlink-2.6.0%2B260-ios-arm64-unsigned.ipa', 'size': 40347377, 'minOSVersion': '13.0'}]}]
# IPA 托管在本仓库 apps/wloc/（首次由下方 ensure_wloc_files 在 Actions 里
# 把 .b64 解码成 .ipa 并提交，之后文件已在仓库里、该函数自动跳过）。
WLOC_ICON = "https://cdn.jsdelivr.net/gh/Aix00026/Aix@main/apps/wloc/icon.png"
WLOC_APPS = [
    {
        "name": "wloc（iOS 18–26）", "bundleIdentifier": "com.yu9191.wloc",
        "developerName": "Yu9191",
        "subtitle": "虚拟定位 · 适用 iOS 18–26 系统",
        "localizedDescription": "wloc 是虚拟定位工具，在地图上选点后修改设备定位。"
                                "本条为 1.2.2 版，适用于 iOS 18–26 系统；"
                                "iOS 27 系统请下载另一条「wloc（iOS 27）」，不要装错版本。",
        "iconURL": WLOC_ICON, "tintColor": "#0A84FF", "category": "utilities",
        "versions": [{"version": "1.2.2", "date": "2026-12-26T02:26:00Z",
                      "downloadURL": "https://raw.githubusercontent.com/Aix00026/Aix/main/apps/wloc/wloc-1.2.2-ios18-26.ipa",
                      "size": 2225644, "minOSVersion": "18.0"}],
    },
    {
        "name": "wloc（iOS 27）", "bundleIdentifier": "com.yu9191.wloc",
        "developerName": "Yu9191",
        "subtitle": "虚拟定位 · 适用 iOS 27 系统",
        "localizedDescription": "wloc 是虚拟定位工具，在地图上选点后修改设备定位。"
                                "本条为 1.3 版，适用于 iOS 27 系统；"
                                "iOS 18–26 系统请下载另一条「wloc（iOS 18–26）」，不要装错版本。",
        "iconURL": WLOC_ICON, "tintColor": "#0A84FF", "category": "utilities",
        "versions": [{"version": "1.3", "date": "2026-12-26T02:26:00Z",
                      "downloadURL": "https://raw.githubusercontent.com/Aix00026/Aix/main/apps/wloc/wloc-1.3-ios27.ipa",
                      "size": 2219788, "minOSVersion": "27.0"}],
    },
]
# LocalDevVPN：官方 jkcoxson/LocalDevVPN（AGPL-3.0）CI 构建的 fakesigned IPA，
# 托管在本仓库 apps/localdevvpn/，机制同 wloc。
LOCALDEVVPN_APP = {
    "name": "LocalDevVPN", "bundleIdentifier": "com.jkcoxson.LocalDevVPN",
    "developerName": "jkcoxson",
    "subtitle": "本地回环 VPN · 适用 iOS 15+ 系统",
    "localizedDescription": "LocalDevVPN 是本地回环 VPN 工具，供 SideStore、StikJIT 等"
                            "侧载工具在设备本机建立回环连接使用。官方开源版需自己签名安装，"
                            "适用于 iOS 15+ 系统。",
    "iconURL": "https://cdn.jsdelivr.net/gh/Aix00026/Aix@main/apps/localdevvpn/icon.png",
    "tintColor": "#0A84FF", "category": "utilities",
    "versions": [{"version": "1.4.0", "date": "2026-12-26T02:29:00Z",
                  "downloadURL": "https://raw.githubusercontent.com/Aix00026/Aix/main/apps/localdevvpn/LocalDevVPN-fakesigned.ipa",
                  "size": 5981318, "minOSVersion": "15.0"}],
}
SEED_APPS = WLOC_APPS + [LOCALDEVVPN_APP]
# 这些 bundleId 的条目由本文件维护，上游合并不得覆盖/吞掉
PROTECTED_BUNDLES = {"com.yu9191.wloc", "com.jkcoxson.LocalDevVPN"}


def ensure_wloc_apps(apps):
    """保证两条 wloc（同 bundleId、不同系统）都在源里且标记正确。

    按 name+bundleId 匹配，不走 by_bundle 去重，避免第二条被吞；
    已存在的条目强制刷新名称/副标题/简介/版本，防止被上游改掉。
    返回是否有变化。
    """
    changed = False
    for seed in SEED_APPS:
        found = None
        for app in apps:
            if (app.get("name") == seed["name"]
                    and app.get("bundleIdentifier") == seed["bundleIdentifier"]):
                found = app
                break
        if found is None:
            apps.append(json.loads(json.dumps(seed)))
            changed = True
            print(f"新增应用: {seed['name']}")
        else:
            fresh = json.loads(json.dumps(seed))
            if found != fresh:
                found.clear()
                found.update(fresh)
                changed = True
                print(f"刷新应用: {seed['name']}")
    return changed


def ensure_wloc_files():
    """首次在 GitHub Actions 里把 apps/wloc/*.b64 解码成 .ipa 并提交回仓库。

    本地运行或 .ipa 已存在时直接跳过；解码后删除 .b64 并同提交推送，
    之后每日更新 checkout 里已有 .ipa，本函数恒为无操作。
    """
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    import base64
    import subprocess
    base = os.path.dirname(os.path.abspath(__file__))
    apps_dir = os.path.join(base, "apps")
    # 收集待解码文件：<target>.b64 单文件，或 <target>.b64.partNN 分片
    groups = {}
    if os.path.isdir(apps_dir):
        for sub in sorted(os.listdir(apps_dir)):
            wdir = os.path.join(apps_dir, sub)
            if not os.path.isdir(wdir):
                continue
            for fname in sorted(os.listdir(wdir)):
                m = re.match(r"(.+\.b64)(?:\.part\d+)?$", fname)
                if m:
                    target = os.path.join(wdir, m.group(1)[:-4])
                    groups.setdefault(target, []).append(os.path.join(wdir, fname))
    pending = [(sorted(srcs), target) for target, srcs in sorted(groups.items())
               if not os.path.exists(target)]
    if not pending:
        return
    for srcs, target in pending:
        text = "".join(open(s, encoding="ascii").read() for s in srcs)
        data = base64.b64decode(text)
        with open(target, "wb") as f:
            f.write(data)
        print(f"已解码 {target}（{len(data)} 字节）")
    def git(*args):
        subprocess.run(["git", "-C", base, *args], check=True)
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    for srcs, target in pending:
        git("add", os.path.relpath(target, base))
        for src in srcs:
            git("rm", "-q", "--cached", os.path.relpath(src, base))
            os.remove(src)
    git("commit", "-m", "Add hosted IPA files (wloc / LocalDevVPN)")
    git("push", "origin", "HEAD:main")
    print("托管 IPA 已提交到仓库")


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


# ---------- 免费签名软件清单 signers.json：每日查官方最新 release ----------
SIGNER_REPOS = [
    ("AltStore", "altstoreio/AltStore", "https://altstore.io",
     "经典免费签名，需电脑装 AltServer 首次安装，同一 Wi-Fi 下自动续签。"),
    ("SideStore", "SideStore/SideStore", "https://sidestore.io",
     "AltStore 的分支，装好后可脱离电脑在手机上续签。"),
    ("Feather", "claration/feather", "https://github.com/claration/feather",
     "开源签名工具，导入自己的证书或 Apple ID 签名安装 IPA。"),
    ("Ksign", "Nyasami/Ksign", "https://github.com/Nyasami/Ksign",
     "开源签名工具，支持添加源、签名安装。"),
]


def update_signers():
    """查四家官方 GitHub 最新 release，更新 signers.json（防掉签/链接失效）。"""
    import datetime
    old = {}
    if os.path.exists(SIGNERS_PATH):
        try:
            with open(SIGNERS_PATH, encoding="utf-8") as f:
                old = {x.get("name"): x for x in json.load(f).get("signers", [])}
        except Exception:  # noqa: BLE001
            old = {}
    signers = []
    for name, repo, homepage, note in SIGNER_REPOS:
        item = dict(old.get(name) or {})
        item.update({"name": name, "repo": repo, "homepage": homepage,
                     "github": f"https://github.com/{repo}", "note": note})
        try:
            rel = fetch_json(f"https://api.github.com/repos/{repo}/releases/latest")
            item["latest_version"] = rel.get("tag_name") or item.get("latest_version", "")
            item["release_url"] = rel.get("html_url") or item.get("release_url", "")
            item["release_date"] = rel.get("published_at") or item.get("release_date", "")
            ipas = [a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(".ipa")]
            if ipas:
                item["download_url"] = ipas[0].get("browser_download_url") or item.get("download_url", "")
            print(f"签名软件 {name}: 最新 {item['latest_version']}")
        except Exception as e:  # noqa: BLE001
            print(f"签名软件 {name} 查 release 失败，保留旧数据: {e}", file=sys.stderr)
        signers.append(item)
    data = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": "用自己的 Apple ID 免费签名，7天有效、到期重签；免费ID同时最多装3个应用。不提供共享证书。",
        "signers": signers,
    }
    with open(SIGNERS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已写入 {SIGNERS_PATH}")


# ---------- 同步 Aix00026 的 GitHub 收藏 ----------
STARRED_USER = "Aix00026"
STARRED_SKIP_PAT = re.compile(r"(补丁|增强版|ultimate|patched|mod版|crack|破解|解锁)", re.I)


def _ipa_bundle_id(url, size):
    """下载 IPA 读 Info.plist 拿 bundleId/版本（上限 200MB，失败返回 None）。"""
    import io
    import plistlib
    import zipfile
    if size and size > 200 * 1024 * 1024:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "aix-updater"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
        z = zipfile.ZipFile(io.BytesIO(data))
        plists = [n for n in z.namelist()
                  if n.count("/") == 2 and n.endswith(".app/Info.plist")]
        if not plists:
            return None
        info = plistlib.loads(z.read(plists[0]))
        if not info.get("CFBundleIdentifier"):
            return None
        return {
            "bundleIdentifier": info["CFBundleIdentifier"],
            "version": str(info.get("CFBundleShortVersionString") or "1.0"),
            "minOSVersion": str(info.get("MinimumOSVersion") or "15.0"),
        }
    except Exception as e:  # noqa: BLE001
        print(f"读 IPA 失败 {url}: {e}", file=sys.stderr)
        return None


def sync_starred(apps, by_bundle):
    """查 Aix00026 收藏：开源 iOS 应用且正式 release 有 IPA 的自动加入，无 IPA 跳过。"""
    try:
        starred = fetch_json(
            f"https://api.github.com/users/{STARRED_USER}/starred?per_page=100")
    except Exception as e:  # noqa: BLE001
        print(f"拉取收藏失败，跳过: {e}", file=sys.stderr)
        return 0
    have_repos = set()
    for a in apps:
        dl = (a.get("versions") or [{}])[0].get("downloadURL", "") or a.get("downloadURL", "")
        repo = parse_repo(dl)
        if repo:
            have_repos.add(f"{repo[0]}/{repo[1]}".lower())
    added = 0
    for r in starred:
        full = r.get("full_name") or ""
        if full.lower() in have_repos or r.get("fork"):
            continue
        desc = (r.get("description") or "").strip()
        if STARRED_SKIP_PAT.search(full + " " + desc) or BLOCK_PAT.search(r.get("name", "")):
            print(f"收藏跳过（改版/补丁类）: {full}")
            continue
        try:
            rel = fetch_json(f"https://api.github.com/repos/{full}/releases/latest")
        except Exception:  # noqa: BLE001
            print(f"收藏跳过（无正式 release）: {full}")
            continue
        ipas = [a for a in rel.get("assets", [])
                if a["name"].lower().endswith(".ipa")]
        if not ipas:
            print(f"收藏跳过（release 无 IPA）: {full}")
            continue
        asset = pick_ipa(rel["assets"], "") or ipas[0]
        meta = _ipa_bundle_id(asset["browser_download_url"], asset.get("size", 0))
        if not meta or meta["bundleIdentifier"] in by_bundle:
            print(f"收藏跳过（bundleId 不可核实或已收录）: {full}")
            continue
        name = r.get("name") or full.split("/")[-1]
        subtitle = (desc[:40] if desc else f"{name} 开源 iOS 应用")
        app = {
            "name": name,
            "bundleIdentifier": meta["bundleIdentifier"],
            "developerName": full.split("/")[0],
            "subtitle": subtitle,
            "localizedDescription": desc or f"{name}：开源 iOS 应用，来自 GitHub 收藏自动同步，详情见仓库 {full}。",
            "iconURL": f"https://github.com/{full.split('/')[0]}.png",
            "tintColor": "#0A84FF",
            "category": "utilities",
            "versions": [{
                "version": meta["version"],
                "date": rel.get("published_at") or "2026-01-01T00:00:00Z",
                "downloadURL": asset["browser_download_url"],
                "size": asset.get("size", 0),
                "minOSVersion": meta["minOSVersion"],
            }],
        }
        apps.append(app)
        by_bundle[meta["bundleIdentifier"]] = app
        have_repos.add(full.lower())
        added += 1
        print(f"收藏新增: {name} ({full})")
    return added


# 图标修复：上游图床404的换官方仓库图标；raw.githubusercontent 并行加载易503，换 jsDelivr CDN
ICON_FIXES = {
    "com.mirazbakis.altload": "https://cdn.jsdelivr.net/gh/mirazbakis/AltLoad@main/site/AltLoad.png",
    "me.cranci.AnimeGen": "https://cdn.jsdelivr.net/gh/cranci1/AnimeGen@main/AnimeGen/Assets.xcassets/AppIcon.appiconset/1024.png",
    "io.bluewallet.bluewallet": "https://cdn.jsdelivr.net/gh/BlueWallet/BlueWallet@master/fastlane/metadata/ios/app_icon.jpg",
    "com.chatsen.chatsen": "https://github.com/chatsen.png",
    "dev.clq.Cosmos-Music-Player": "https://cdn.jsdelivr.net/gh/clquwu/Cosmos-Music-Player@main/Cosmos%20Music%20Player/Assets.xcassets/AppIcon.appiconset/output-onlinepngtools(2).png",
    "app.Eclipse.Soupy": "https://cdn.jsdelivr.net/gh/Soupy-dev/Eclipse@main/Eclipse/Assets.xcassets/AppIcon.appiconset/Default.png",
    "moe.mkpwnz.Hanami": "https://cdn.jsdelivr.net/gh/oolxg/Hanami@master/Hanami/Assets.xcassets/AppIcon.appiconset/icon@2x.png",
    "com.KaraWilson.JellyBook": "https://cdn.jsdelivr.net/gh/JellyBookOrg/JellyBook@main/assets/images/Icon.png",
    "com.otraku.app": "https://cdn.jsdelivr.net/gh/lotusprey/otraku@main/fastlane/metadata/android/en-US/images/icon.png",
    "com.pikatorrent.PikaTorrent": "https://cdn.jsdelivr.net/gh/G-Ray/pikatorrent@main/app/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024@1x.png",
    "dev.bartuzen.qbitcontroller": "https://cdn.jsdelivr.net/gh/Bartuzen/qBitController@master/iosApp/iosApp/Assets.xcassets/AppIcon.appiconset/app-icon-1024.png",
    "com.yuroyami.syncplay.iosApp": "https://cdn.jsdelivr.net/gh/yuroyami/syncplay-mobile@master/iosApp/src/Assets.xcassets/AppIcon.appiconset/AppIcon-1024.png",
    "io.github.brainer00.eirenyu": "https://cdn.jsdelivr.net/gh/Brainer-00/EirenYu@main/ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024@1x.png",
}
ICON_KEEP_RAW = {"BitChord", "EscapeOS", "Getipa", "HermesEnabler", "Kelivo", "Mori",
                 "Orca", "Playport", "UTM", "红果独立版"}  # jsDelivr 403，保留 raw


def fix_icons(apps):
    for a in apps:
        if a.get("bundleIdentifier") in ICON_FIXES:
            a["iconURL"] = ICON_FIXES[a["bundleIdentifier"]]
        elif a.get("name") not in ICON_KEEP_RAW:
            m = re.match(r"https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(?:refs/heads/)?([^/]+)/(.+)",
                         a.get("iconURL") or "")
            if m:
                a["iconURL"] = (f"https://cdn.jsdelivr.net/gh/{m.group(1)}/{m.group(2)}"
                                f"@{m.group(3)}/{m.group(4)}")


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
            if not bid or bid in PROTECTED_BUNDLES:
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
                if name in ZH_INTRO:
                    app["subtitle"], app["localizedDescription"] = ZH_INTRO[name]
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

    for extra in EXTRA_APPS:
        if extra["bundleIdentifier"] not in by_bundle:
            apps.append(json.loads(json.dumps(extra)))
            by_bundle[extra["bundleIdentifier"]] = apps[-1]
            changed = True
            print(f"新增应用: {extra['name']}")

    # wloc 双系统版本（同 bundleId 并存，不走 by_bundle 去重）
    ensure_wloc_files()
    if ensure_wloc_apps(apps):
        changed = True

    # 1.5 同步 Aix00026 的 GitHub 收藏
    if sync_starred(apps, by_bundle):
        changed = True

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

    # 强制中文副标题种子保护（上游刷新/私有源旧文案不覆盖）
    for app in apps:
        if app.get("name") in ("GlassForSlabs",):
            app["subtitle"], app["localizedDescription"] = ZH_INTRO[app["name"]]
            changed = True
    fix_icons(apps)
    apps.sort(key=sort_key)
    write_preview(source)
    update_signers()
    if changed:
        with open(SOURCE_PATH, "w", encoding="utf-8") as f:
            json.dump(source, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"已写入 {SOURCE_PATH}，共 {len(apps)} 个应用")
    else:
        print("无变化")


if __name__ == "__main__":
    main()
