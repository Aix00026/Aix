# 叶一恒的源

收录 GitHub 上开源 iOS 应用的 AltStore 格式签名源，每日自动更新。只收录开源免费应用，不收录破解付费应用。

## 源网址

```
https://raw.githubusercontent.com/Aix00026/aix-source/main/source.json
```

## 网页版浏览

```
https://aix00026.github.io/aix-source/
```

网页版可以按右侧竖排 A-Z 索引快速找软件，也能搜索应用名或用途，点应用看中文说明和下载 IPA，顶部还有「复制源网址」按钮。页面直接读取同仓库的 `source.json`，每日更新后自动同步。

开启方法（仓库建好后做一次）：仓库 **Settings → Pages → Build and deployment**，Source 选 **Deploy from a branch**，Branch 选 **main**、目录选 **/ (root)**，保存后等一两分钟即可打开上面的网址。

## 如何添加

在 AltStore / SideStore / Feather 等签名软件里，进入「源 / Sources」→「添加源 / Add Source」，把上面的网址粘贴进去即可。添加后在源里就能看到全部应用，选一个下载签名安装。

## 每日自动更新

仓库的 GitHub Actions 每天北京时间 08:00 自动运行 `update.py`：

1. 拉取 AltGallery、SideStore 社区源等多个免费开源源，合并新增应用（跳过改版/破解类）；每个应用带中文用途说明，应用按 A-Z 排序；
2. 遍历源里每个应用，检查其 GitHub 仓库的最新 release，有新版 IPA 就更新版本号、下载链接和大小；
3. 有变化时自动提交，源网址不变，你在签名软件里刷新源即可看到新版。

也可以在 Actions 页面手动触发「每日更新源」立即更新。
