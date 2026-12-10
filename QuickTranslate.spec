# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（F4 瘦身，F15 切 PyQt6）。

源码同时支持 PyQt6 / PyQt5，打包主线用 PyQt6：显式排除用不到的 Qt 模块，
并在 Analysis 之后剔除 Qt6 hook 顺带收集进来的 Qml/Quick/Svg/ANGLE/翻译等大文件。
瘦身依据见 README「打包」一节与 docs/功能开发计划.md F4 / F15。
"""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

excludes = [
    # 计划里点名的旧依赖与无用模块
    'openai', 'win32', 'pythoncom', 'pywintypes',
    'tkinter', 'unittest', 'doctest', 'pydoc', 'lib2to3',
    # 用不到的 Qt 模块
    'PyQt6.QtPrintSupport', 'PyQt6.QtSvg',
    'PyQt6.QtQml', 'PyQt6.QtQuick', 'PyQt6.QtTest', 'PyQt6.QtSql',
    'PyQt6.QtXml', 'PyQt6.QtOpenGL', 'PyQt6.QtDBus', 'PyQt6.QtWebSockets',
]

# 截图翻译：winrt（pywinrt）投影模块不在静态 import 图里——运行时按名加载，
# _table.pywinrt 还是数据文件。PyInstaller 6.22.3 本身没有 winrt hook 目录，
# 靠 winrt 自带 hook-winrt.py 收集 table；这里再把模块名显式钉死，
# 避免 hook 未生效时 onefile 在 import 阶段就报 ModuleNotFoundError。
WINRT_HIDDENIMPORTS = [
    'winrt.system',
    'winrt.runtime._internals',
    'winrt.windows.foundation',
    'winrt.windows.foundation.collections',
    'winrt.windows.globalization',
    'winrt.windows.graphics.imaging',
    'winrt.windows.media.ocr',
    'winrt.windows.storage',
    'winrt.windows.storage.streams',
]

# 截图翻译默认 OCR：RapidOCR + PP-OCRv6 tiny。
# rapidocr 在 ocr_rapid 里是延迟导入，静态分析看不到；onnxruntime 由 hooks-contrib 收集 DLL。
# tiny 模型（det 1.8MB + rec 4.5MB + cls 0.6MB）放在 assets/ocr_models，打包进 ocr_models/，
# 运行时 ocr_rapid.model_dir() 优先用 _MEIPASS/ocr_models，无需联网下载。
RAPIDOCR_HIDDENIMPORTS = collect_submodules('rapidocr') + [
    'rapidocr', 'onnxruntime', 'onnxruntime.capi', 'cv2', 'numpy',
    'yaml', 'omegaconf', 'requests', 'tqdm', 'shapely', 'pyclipper', 'colorlog',
]
RAPIDOCR_DATAS = collect_data_files('rapidocr', includes=['**/*.yaml', '**/*.txt'])

a = Analysis(
    ['qt.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('assets/icon.ico', 'assets'),
        ('assets/icon.png', 'assets'),
        ('assets/ocr_models', 'ocr_models'),
    ] + RAPIDOCR_DATAS,
    hiddenimports=WINRT_HIDDENIMPORTS + RAPIDOCR_HIDDENIMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# Qt6 的 hook 会把 Qt6/bin 下全部 DLL 收进来。这里按文件名剔除：
# - Qml/Quick/Svg/WebSockets：本项目不用
# - opengl32sw / libGLESv2 / libEGL / d3dcompiler_47：ANGLE/软件 OpenGL，纯 Widgets 不需要
# - opencv_videoio_ffmpeg：RapidOCR 只做图像识别不碰视频解码，删掉省约 16 MB（实测 import cv2
#   与识别都不需要它，OpenCV 只在 VideoCapture 时按需加载）
# Qt6Network 必须保留：单实例靠 QLocalServer/QLocalSocket，连带 libcrypto/libssl 一起保留
_DROP_BINARIES = (
    'qt6qml', 'qt6qmlmodels', 'qt6quick', 'qt6svg', 'qt6websockets',
    'opengl32sw', 'libglesv2', 'libegl', 'd3dcompiler_47',
    'opencv_videoio_ffmpeg',
)
a.binaries = [
    b for b in a.binaries
    if not any(p in b[0].replace('\\', '/').lower() for p in _DROP_BINARIES)
]

# 无关插件目录/文件：bearer、generic、iconengines(svg)、非 ico/png 图片格式
_DROP_PLUGIN_PARTS = (
    '/plugins/bearer/', '/plugins/generic/',
    '/plugins/iconengines/', '/plugins/audio/', '/plugins/mediaservice/',
    '/imageformats/qgif', '/imageformats/qjpeg', '/imageformats/qtiff',
    '/imageformats/qwebp', '/imageformats/qicns', '/imageformats/qtga',
    '/imageformats/qwbmp', '/imageformats/qpdf',
)
a.binaries = [
    b for b in a.binaries
    if not any(p in b[0].replace('\\', '/').lower() for p in _DROP_PLUGIN_PARTS)
]
# Qt 自带翻译文件用不上（界面全是自绘中文/英文）
a.datas = [
    d for d in a.datas
    if '/qt6/translations/' not in d[0].replace('\\', '/').lower()
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='QuickTranslate',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/icon.ico'],
)
