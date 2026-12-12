[app]
title = 枕包尺寸计算
package.name = pillowpack
package.domain = org.local.pillowpack
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,json,ttf,txt,tcc,otf
version = 1.0.1

# 依赖：
#   - reportlab 不写版本号！p4a 有自己的 reportlab recipe（固定 hg 版本 + freetype 补丁），
#     写 reportlab==5.0.0 会让 p4a 找不到匹配版本而构建失败。
#   - Pillow 用 recipe 目录名（大写 P）。
#   - kivy 用 p4a 自带 recipe，写死 stable 更稳；如要指定版本可写 kivy==2.3.2。
requirements = python3,kivy,reportlab,Pillow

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

# p4a 参数：给 reportlab recipe 的字体下载留足超时；挂墙环境可打开下方镜像
# p4a.extra_args = --window
# 国内网络若 hg.reportlab.com / pfbfer 字体下载失败，可尝试挂代理后重试。

[buildozer]
log_level = 2
warn_on_root = 1
