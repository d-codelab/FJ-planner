"""生成可直接双击打开的单文件便携版，并打包成 zip 发给别人。
用法:  python build_portable.py
产物:  甲板地图编辑器-便携版.html  +  甲板地图编辑器-便携包.zip
"""
import json
import os
import re
import zipfile
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_HTML = os.path.join(HERE, "甲板地图编辑器.html")
SCENE = os.path.join(HERE, "fjj.scene.json")
OUT_HTML = os.path.join(HERE, "甲板地图编辑器-便携版.html")

# ── 1. 读取数据 ──
scene = json.load(open(SCENE, encoding="utf-8"))
# 清理测试残留
scene["aircraft"] = scene.get("aircraft", [])

html = open(SRC_HTML, encoding="utf-8").read()

# ── 2. 把数据内嵌进 HTML（放在脚本最前面，供 loadScene 使用）──
embedded = (
    "<script>\n"
    "/* 内嵌地图数据：便携版专用，双击打开即可使用 */\n"
    "const EMBEDDED_SCENE = "
    + json.dumps(scene, ensure_ascii=False)
    + ";\n"
    "</script>\n"
)

# 插在第一个 <script> 之前
idx = html.find("<script>")
if idx < 0:
    raise SystemExit("未找到 <script> 标签")
html_out = html[:idx] + embedded + html[idx:]

# ── 3. 便携版标注 ──
html_out = html_out.replace(
    "<title>福建舰甲板地图编辑器</title>",
    "<title>福建舰甲板地图编辑器（便携版）</title>",
)

open(OUT_HTML, "w", encoding="utf-8").write(html_out)
print(f"✓ 生成便携版: {os.path.basename(OUT_HTML)}  "
      f"({os.path.getsize(OUT_HTML)/1024:.0f} KB)")

# ── 4. 打包 zip ──
ZIP = os.path.join(HERE, "甲板地图编辑器-便携包.zip")

# 组装一个干净的发布目录
RELEASE = os.path.join(HERE, "_release")
if os.path.exists(RELEASE):
    shutil.rmtree(RELEASE)
os.makedirs(RELEASE)

shutil.copy2(OUT_HTML, os.path.join(RELEASE, "deck-map-editor.html"))

README = """福建舰甲板地图编辑器 · 便携版
=====================================

【怎么用】
双击「甲板地图编辑器-便携版.html」，用 Chrome / Edge 打开即可。
无需安装任何软件，地图数据已经打包在文件里。

【能做什么】
· 拖动编辑机位、H 点、充电口、油口、弹射器、舰岛、升降梯
· 放飞机，飞机只能落在合法落点（P 机位 / T 机位 / C 弹射器最左端）
· 滚轮旋转任意对象的朝向
· 拖动多边形顶点修改降落区/舰岛形状
· Ctrl+Z 撤销、Ctrl+Y 重做

【改动存在哪】
便携版没有后台服务，改动保存在「本机浏览器缓存」里，
关掉再打开会保留（同一个浏览器、同一个文件路径）。

【怎么导出给别人】
改完点右上角「导出 JSON」，会下载一个 json 文件，
把这个文件发给需要的人，替换掉他那边导入即可。

【注意】
· 请固定用同一个浏览器打开同一个文件，否则缓存可能对不上。
· 换电脑或换浏览器后，地图会回到内嵌的初始状态。
· 如果打开了却没看到地图，按 Ctrl+F5 强制刷新一次。
· 需要"改动直接写进磁盘文件"的完整功能，请用完整版（需要 Node.js）。

初始数据：18 个 P 机位、3 个 T 机位、5 个 H 点、8 个充电口、
9 个油口、3 条弹射器、2 个升降梯（E1/E2）、降落区、舰岛。
"""
open(os.path.join(RELEASE, "README.txt"), "w", encoding="utf-8").write(README)

with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    for fn in sorted(os.listdir(RELEASE)):
        # 关键：显式写入 UTF-8 文件名标志，避免 Windows 解压中文名乱码
        zi = zipfile.ZipInfo(fn)
        zi.flag_bits |= 0x800
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.external_attr = 0o644 << 16
        with open(os.path.join(RELEASE, fn), "rb") as fh:
            z.writestr(zi, fh.read())

print(f"✓ 已打包: {os.path.basename(ZIP)}  "
      f"({os.path.getsize(ZIP)/1024:.0f} KB)")
print("  包含:", ", ".join(os.listdir(RELEASE)))

# 清理中间目录
shutil.rmtree(RELEASE)
