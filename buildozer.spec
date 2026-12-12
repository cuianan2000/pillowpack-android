[app]
title = 枕包尺寸计算
package.name = pillowpack
package.domain = org.local.pillowpack
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,ttf,txt,tcc,otf,afm,pfb
# private_version 由 version 生成；p4a 用它比对 disk 上的 private.version，
# 相同就跳过解压 private.tar —— 覆盖安装若不改版本号，手机会一直跑第一次解压的旧代码。
# 每次发新版必须改这里（同时改 main.py 的 APP_VERSION）。
version = 2.0.0
android.numeric_version = 20261213

# 依赖：
#   - reportlab 4.2.5 已把纯 Python 源码随项目放在 ./reportlab 目录，
#     不再交给 p4a recipe 下载（hg.reportlab.com 现在返回 403，必然构建失败）。
#     版本纯 Python 安装即可，不需要 C 扩展。
#   - Pillow 必须保留：reportlab.lib.utils 顶层就 import PIL.Image，缺了运行时报错。
#   - kivy 用 p4a 自带 recipe，写死 stable 更稳。
requirements = python3,kivy,Pillow

# 需要打包进去的资源目录（中文字体 simhei.ttf 在此）
source.include_dirs = fonts
# 排除调试脚本与本地构建产物，避免被打进 APK
source.exclude_dirs = .buildozer,bin,output,__pycache__,.kivy_home
source.exclude_files = _debug2.py,_debug3.py,_debug_font.py,_diag.py,_diag2.py,_fix_title.py,_test_direct.py,_test_path.py,build_apk.sh,构建说明.md

# 入口脚本
entrypoint = main.py

# Android API：用经过 p4a 验证的版本组合，避免新版 API 兼容问题
android.api = 33
android.minapi = 21
android.arch = arm64-v8a
# NDK 让 buildozer 自动选择；若报 NDK 编译错，再加 android.ndk = 25.5.5879351

# 云端构建：自动接受 Android SDK 许可，避免 CI 里交互卡住
android.accept_sdk_license = True

# 权限：仅外存读写（PDF 输出到 app 私有目录其实不需要，但保留以便将来导出到 Downloads）
android.permissions = WRITE_EXTERNAL_STORAGE, READ_EXTERNAL_STORAGE
android.max_aspect = 2.1
android.orientation = portrait
fullscreen = 0

# 方向锁
orientation = portrait

# 图标/启动图（可选，当前未提供，用默认）
icon.filename =
presplash.filename =

# 说明：PDF 导出使用项目内自带的 reportlab（纯 Python），不依赖外部下载。
# p4a.extra_args = --window

[buildozer]
log_level = 2
warn_on_root = 1
