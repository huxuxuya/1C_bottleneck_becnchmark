#!/usr/bin/env python3
"""Render the configured EDT Form.form with the pinned BslEdit preview core."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[2]
FORM = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
MODULE = FORM.with_name("Module.bsl")
CORE = ROOT / "tools/form-preview/vendor/core"
MANIFEST = CORE / "assets.manifest.json"
LOCK = ROOT / "tools/form-preview/core-lock.json"
OUTPUT_ROOT = ROOT / "build/form-preview"
VIEWPORTS = ((1280, 720), (1440, 900), (1920, 1080))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def snapshot_id(form_bytes: bytes, module_bytes: bytes) -> str:
    digest = hashlib.sha256()
    digest.update(b"Form.form\0")
    digest.update(form_bytes)
    digest.update(b"\0Module.bsl\0")
    digest.update(module_bytes)
    return digest.hexdigest()[:16]


def chrome_binary() -> str:
    candidates = [os.environ.get("CHROME_BIN")]
    candidates.extend((
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("google-chrome"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ))
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise RuntimeError(
        "Не найден Chromium/Google Chrome. Установите Chrome или задайте CHROME_BIN "
        "путём к исполняемому файлу."
    )


def checked_manifest() -> tuple[dict, list[str], list[str]]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if lock.get("repository") != "alonehobo/BslEdit" or not lock.get("commit"):
        raise RuntimeError("core-lock.json должен содержать источник и закреплённый commit")
    scripts = manifest.get("scripts", [])
    styles = manifest.get("styles", [])
    required_scripts = lock["loadedScripts"]
    required_styles = lock["loadedStyles"]
    if any(name not in scripts for name in required_scripts):
        raise RuntimeError("В upstream assets.manifest.json отсутствует обязательный скрипт")
    ordered_scripts = [name for name in scripts if name in required_scripts]
    if ordered_scripts != required_scripts:
        raise RuntimeError("Порядок обязательных скриптов отличается от assets.manifest.json")
    ordered_styles = [name for name in styles if name in required_styles]
    if set(ordered_styles) != set(required_styles):
        raise RuntimeError("В upstream assets.manifest.json отсутствует обязательный стиль")
    for name in ordered_scripts + ordered_styles + [manifest["sprite"]]:
        if not (CORE / "browser" / name).is_file():
            raise RuntimeError(f"Не найден файл ядра из assets.manifest.json: {name}")
    if not (CORE / "browser" / manifest["stdPictures"]).is_dir():
        raise RuntimeError("Не найден каталог стандартных картинок из assets.manifest.json")
    for relative, expected in lock["verifiedGitBlobShas"].items():
        path = CORE / "LICENSE" if relative == "LICENSE" else CORE / relative
        data = path.read_bytes()
        blob_sha = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
        if blob_sha != expected:
            raise RuntimeError(f"Pinned-файл {relative} изменён: {blob_sha}, ожидался {expected}")
    return manifest, ordered_scripts, ordered_styles


def build_html(output_dir: Path, form_bytes: bytes, source_form_sha: str,
               source_module_sha: str, build_id: str,
               manifest: dict, scripts: list[str], styles: list[str]) -> str:
    vendor_dir = CORE / "browser"
    rel = lambda path: Path(os.path.relpath(path, output_dir)).as_posix()
    style_tags = "\n".join(
        f'<link rel="stylesheet" href="{html.escape(rel(vendor_dir / style), quote=True)}">'
        for style in styles
    )
    script_tags = "\n".join(
        f'<script src="{html.escape(rel(vendor_dir / script), quote=True)}"></script>'
        for script in scripts
    )
    sprite = (vendor_dir / manifest["sprite"]).read_text(encoding="utf-8")
    form_b64 = base64.b64encode(form_bytes).decode("ascii")
    return f'''<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Предпросмотр управляемой формы EDT</title>
{style_tags}
<style>
html, body {{ margin: 0 !important; padding: 0 !important; width: 100%; height: 100%; overflow: hidden !important; }}
body {{ display: block !important; font-family: "Segoe UI", Arial, sans-serif; }}
#preview-mount {{ position: fixed; inset: 0; width: 100vw; height: 100vh; overflow: auto; background: #fff; }}
#preview-mount > .fp-root {{ min-width: 100%; min-height: 100%; }}
#preview-status {{ display: none; }}
</style>
{script_tags}
</head>
<body data-snapshot="{build_id}" data-form-sha256="{source_form_sha}" data-module-sha256="{source_module_sha}">
<div id="preview-mount"></div>
<div id="preview-status" aria-hidden="true"></div>
<div id="preview-report" data-json=""></div>
<div id="preview-error" data-message=""></div>
<div id="preview-sprite" aria-hidden="true" style="display:none">{sprite}</div>
<script id="form-source" type="application/octet-stream">{form_b64}</script>
<script>
(function () {{
    'use strict';
    var status = document.getElementById('preview-status');
    var reportNode = document.getElementById('preview-report');
    var errorNode = document.getElementById('preview-error');
    var mount = document.getElementById('preview-mount');
    var base = {{
        snapshotId: {json.dumps(build_id)},
        formSha256: {json.dumps(source_form_sha)},
        moduleSha256: {json.dumps(source_module_sha)},
        renderer: 'BslEdit 1c-preview-core',
        upstreamCommit: {json.dumps(json.loads(LOCK.read_text(encoding='utf-8'))['commit'])}
    }};

    function rect(el) {{
        var r = el.getBoundingClientRect();
        return {{ x: r.x, y: r.y, width: r.width, height: r.height,
            right: r.right, bottom: r.bottom }};
    }}
    function isDisplayed(el) {{
        for (var n = el; n && n !== document.body; n = n.parentElement) {{
            var style = getComputedStyle(n);
            if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) return false;
        }}
        var r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    }}
    function collect() {{
        var w = window.innerWidth, h = window.innerHeight;
        var selector = '#preview-mount .fp-item[data-tag], #preview-mount [data-tag][data-name], #preview-mount [data-tag][data-id]';
        var candidates = Array.from(document.querySelectorAll(selector));
        var seen = new Set(), items = [], warnings = [];
        candidates.forEach(function (el) {{
            var id = el.dataset.id || '';
            var name = el.dataset.name || '';
            var tag = el.dataset.tag || '';
            var key = [id, name, tag, el.className].join('|');
            if (seen.has(key)) return;
            seen.add(key);
            var r = rect(el), rendered = isDisplayed(el);
            var inViewport = rendered && r.right > 0 && r.bottom > 0 && r.x < w && r.y < h;
            var over = {{ left: Math.max(0, -r.x), top: Math.max(0, -r.y),
                right: Math.max(0, r.right - w), bottom: Math.max(0, r.bottom - h) }};
            var grid = el.querySelector('.fp-table-mock');
            var gridTable = grid && grid.querySelector('table');
            var gridGeometry = grid ? {{clientWidth:grid.clientWidth,scrollWidth:grid.scrollWidth,
                tableWidth:gridTable ? gridTable.getBoundingClientRect().width : null,
                tableScrollWidth:gridTable ? gridTable.scrollWidth : null}} : null;
            var overflow = {{ horizontal: el.scrollWidth > el.clientWidth + 1,
                vertical: el.scrollHeight > el.clientHeight + 1,
                scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
                scrollHeight: el.scrollHeight, clientHeight: el.clientHeight }};
            var text = (el.innerText || el.getAttribute('aria-label') || el.title || '')
                .replace(/\\s+/g, ' ').trim().slice(0, 180);
            var item = {{ id: id, name: name, tag: tag, className: String(el.className || ''),
                text: text, geometry: r, visible: rendered, visibleInViewport: inViewport,
                viewportOverflowPx: over, contentOverflow: overflow, tableGrid: gridGeometry }};
            items.push(item);
            if (rendered && (over.left > 1 || over.right > 1 || over.top > 1 || over.bottom > 1))
                warnings.push({{ type: 'item-outside-viewport', item: name || id || tag,
                    id: id, tag: tag, overflowPx: over }});
            if (rendered && (overflow.horizontal || overflow.vertical))
                warnings.push({{ type: 'item-content-overflow', item: name || id || tag,
                    id: id, tag: tag, scroll: overflow }});
            if (rendered && tag === 'Table' && gridGeometry && gridGeometry.scrollWidth > gridGeometry.clientWidth + 1)
                warnings.push({{type:'table-horizontal-overflow',item:name || id || tag,id:id,
                    scrollWidth:gridGeometry.scrollWidth,clientWidth:gridGeometry.clientWidth,
                    tableWidth:gridGeometry.tableWidth}});
        }});
        var root = mount.classList.contains('fp-root') ? mount : mount.querySelector('.fp-root');
        var body = mount.querySelector('.fp-body');
        [{{name:'mount',el:mount}}, {{name:'form-root',el:root}}, {{name:'form-body',el:body}}].forEach(function (entry) {{
            if (!entry.el) return;
            var el = entry.el, r = rect(el);
            if (r.right > w + 1 || r.x < -1)
                warnings.push({{type:'container-horizontal-overflow',container:entry.name,
                    x:r.x,right:r.right,viewportWidth:w,scrollWidth:el.scrollWidth,clientWidth:el.clientWidth}});
            if (el.scrollWidth > el.clientWidth + 1)
                warnings.push({{type:'container-content-overflow',container:entry.name,
                    axis:'horizontal',scrollWidth:el.scrollWidth,clientWidth:el.clientWidth}});
            if (el.scrollHeight > el.clientHeight + 1)
                warnings.push({{type:'container-content-overflow',container:entry.name,
                    axis:'vertical',scrollHeight:el.scrollHeight,clientHeight:el.clientHeight}});
        }});
        var visibleCount = items.filter(function (x) {{ return x.visibleInViewport; }}).length;
        return {{ viewport: {{width:w,height:h,deviceScaleFactor:window.devicePixelRatio}},
            itemCount:items.length, visibleCount:visibleCount, items:items, warnings:warnings,
            mount:mount.getBoundingClientRect().toJSON(), formRoot:root ? rect(root) : null,
            page:{{scrollWidth:document.documentElement.scrollWidth,scrollHeight:document.documentElement.scrollHeight,
                clientWidth:document.documentElement.clientWidth,clientHeight:document.documentElement.clientHeight}} }};
    }}
    function publish(model, conversion) {{
        var result = {{status:'ok', snapshotId:base.snapshotId, renderer:base.renderer,
            upstreamCommit:base.upstreamCommit, conversion:conversion, model:{{formName:'ЗапускБенчмарка'}},
            limitations:['BSL не исполняется; данные и состояние ИБ не загружаются.',
                'Динамические значения, события, условия видимости BSL и содержимое таблиц не вычисляются.'],
            layout:collect()}};
        reportNode.setAttribute('data-json', encodeURIComponent(JSON.stringify(result)));
        status.textContent = 'ready';
    }}
    function fail(error) {{
        var result = {{status:'error', snapshotId:base.snapshotId,
            message:String(error && error.message || error), stack:String(error && error.stack || '')}};
        errorNode.setAttribute('data-message', result.message);
        reportNode.setAttribute('data-json', encodeURIComponent(JSON.stringify(result)));
        status.textContent = 'error';
    }}
    try {{
        var bytes = atob(document.getElementById('form-source').textContent.trim());
        var source = new Uint8Array(bytes.length);
        for (var i = 0; i < bytes.length; i++) source[i] = bytes.charCodeAt(i);
        var formText = new TextDecoder('utf-8').decode(source);
        var converted = window.ProjFormConverter.convert(formText);
        if (!converted.ok) throw new Error('Form.form conversion failed: ' + converted.reason);
        /* The pinned d24f908 converter prefixes qualifier names twice (for
         * example v8:v8:Length). Repair only those known generated tags; keep
         * the upstream source files untouched and report each repair. */
        var badTags = converted.xml.match(/v8:v8:(?:Length|AllowedLength|Digits|FractionDigits|AllowedSign|DateFractions)(?=[\\s/>])/g) || [];
        converted.xml = converted.xml.replace(/(\\/?)v8:v8:(Length|AllowedLength|Digits|FractionDigits|AllowedSign|DateFractions)(?=[\\s/>])/g, '$1v8:$2');
        var parsed = window.FormPreview.parse(converted.xml, null, null, null, null, null, null, 'Taxi');
        if (!parsed || parsed.error || !parsed.model) throw new Error(parsed && parsed.error || 'FormPreview.parse returned no model');
        window.FormPreview.render(parsed.model, mount, {{}});
        requestAnimationFrame(function () {{ requestAnimationFrame(function () {{ publish(parsed.model, {{format:converted.format,
            repairedCoreQualifierTags:badTags.length}}); }}); }});
    }} catch (error) {{ fail(error); }}
}})();
</script>
</body>
</html>
'''


class ReportParser:
    def __init__(self) -> None:
        self.report = ""
        self._in_report = False

    def feed(self, text: str) -> None:
        self._buffer = text

    def parse(self) -> dict:
        match = re.search(r'<div id="preview-report" data-json="([^"]*)"', self._buffer)
        if not match:
            raise RuntimeError("Chromium не вернул #preview-report; проверьте ошибку рендерера и Chrome")
        try:
            return json.loads(unquote(html.unescape(match.group(1))))
        except (json.JSONDecodeError, ValueError) as exc:
            raise RuntimeError(f"Некорректный JSON отчёта Chromium: {exc}") from exc


def run_viewport(chrome: str, html_file: Path, screenshot: Path, width: int, height: int) -> dict:
    def base_command(profile: str, outer_width: int, outer_height: int) -> list[str]:
        command = [
            chrome, "--headless=new", "--disable-gpu", "--disable-background-networking",
            "--disable-component-update", "--disable-sync", "--no-first-run", "--hide-scrollbars",
            "--force-device-scale-factor=1", f"--window-size={outer_width},{outer_height}",
            "--virtual-time-budget=2500", f"--user-data-dir={profile}", html_file.resolve().as_uri(),
        ]
        if sys.platform.startswith("linux"):
            command.insert(1, "--no-sandbox")
        return command

    outer_width, outer_height = width, height
    report = None
    for _ in range(3):
        with tempfile.TemporaryDirectory(prefix="form-preview-dom-") as profile:
            command = base_command(profile, outer_width, outer_height)[:-1] + ["--dump-dom", html_file.resolve().as_uri()]
            proc = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=90)
        parser = ReportParser()
        parser.feed(proc.stdout)
        report = parser.parse()
        if proc.returncode != 0:
            raise RuntimeError(f"Chromium завершился с кодом {proc.returncode}: {proc.stderr[-3000:]}")
        if report.get("status") != "ok":
            raise RuntimeError(f"Ошибка рендеринга в {width}x{height}: {report.get('message')}\n{report.get('stack','')}")
        actual = report["layout"]["viewport"]
        delta_width = width - actual["width"]
        delta_height = height - actual["height"]
        if delta_width == 0 and delta_height == 0:
            break
        outer_width += delta_width
        outer_height += delta_height
    else:
        raise RuntimeError(f"Не удалось получить viewport {width}x{height}; Chromium сообщил {actual}")
    raw_screenshot = screenshot.with_name(screenshot.stem + ".raw.png")
    with tempfile.TemporaryDirectory(prefix="form-preview-shot-") as profile:
        command = base_command(profile, outer_width, outer_height)[:-1] + [f"--screenshot={raw_screenshot}", html_file.resolve().as_uri()]
        shot_proc = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=90)
    if shot_proc.returncode != 0:
        raise RuntimeError(f"Chromium не создал кадр {width}x{height}: {shot_proc.stderr[-3000:]}")
    if not raw_screenshot.is_file() or raw_screenshot.stat().st_size < 1024:
        raise RuntimeError(f"Chromium не создал PNG: {screenshot}")
    if outer_width != width or outer_height != height:
        sips = shutil.which("sips")
        if not sips:
            raise RuntimeError("Chromium создал кадр с рамкой; для обрезки до viewport на macOS нужен sips")
        crop = subprocess.run([sips, "-c", str(height), str(width), "--cropOffset", "0", "0",
                               str(raw_screenshot), "--out", str(screenshot)],
                              text=True, capture_output=True)
        if crop.returncode != 0:
            raise RuntimeError(f"sips не обрезал кадр до viewport: {crop.stderr}")
        raw_screenshot.unlink()
    else:
        raw_screenshot.replace(screenshot)
    if not screenshot.is_file() or screenshot.stat().st_size < 1024:
        raise RuntimeError(f"Chromium не создал PNG: {screenshot}")
    return report


def main() -> int:
    if not FORM.is_file() or not MODULE.is_file():
        raise RuntimeError(f"Не найдены пилотная форма и/или модуль: {FORM}")
    manifest, scripts, styles = checked_manifest()
    form_bytes = FORM.read_bytes()
    module_bytes = MODULE.read_bytes()
    form_sha = sha256(form_bytes)
    module_sha = sha256(module_bytes)
    build_id = snapshot_id(form_bytes, module_bytes)
    output = OUTPUT_ROOT / build_id
    output.mkdir(parents=True, exist_ok=True)
    html_file = output / "preview.html"
    html_file.write_text(build_html(output, form_bytes, form_sha, module_sha, build_id,
                                    manifest, scripts, styles), encoding="utf-8")
    chrome = chrome_binary()
    elements = {
        "snapshotId": build_id,
        "source": {"form": str(FORM.relative_to(ROOT)), "formSha256": form_sha,
                   "module": str(MODULE.relative_to(ROOT)), "moduleSha256": module_sha},
        "renderer": {"repository": "https://github.com/alonehobo/BslEdit",
                     "commit": json.loads(LOCK.read_text(encoding="utf-8"))["commit"]},
        "conversion": {},
        "viewports": {},
    }
    warnings = {
        "snapshotId": build_id,
        "coordinateUnit": "CSS pixels; origin is the top-left of the rendered form viewport",
        "checks": {
            "item-outside-viewport": "visible element bounds cross a viewport edge",
            "item-content-overflow": "element scroll size exceeds its client size",
            "table-horizontal-overflow": "rendered table grid is wider than its visible client area",
            "container-content-overflow": "form container has scrollable content beyond its client area",
        },
        "viewports": {},
    }
    for width, height in VIEWPORTS:
        key = f"{width}x{height}"
        shot = output / f"{key}.png"
        report = run_viewport(chrome, html_file, shot, width, height)
        conversion = report.get("conversion", {})
        if elements["conversion"] and elements["conversion"] != conversion:
            raise RuntimeError("Результат конвертации формы различается между разрешениями")
        elements["conversion"] = conversion
        layout = report.pop("layout")
        elements["viewports"][key] = layout
        warnings["viewports"][key] = layout["warnings"]
        print(f"{key}: {shot.relative_to(ROOT)}; элементов={layout['itemCount']}; "
              f"видимы={layout['visibleCount']}; предупреждений={len(layout['warnings'])}")
    (output / "elements.json").write_text(json.dumps(elements, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "layout-warnings.json").write_text(json.dumps(warnings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    metadata = {"snapshotId": build_id, "formSha256": form_sha, "moduleSha256": module_sha,
                "chrome": subprocess.run([chrome, "--version"], text=True, capture_output=True, check=True).stdout.strip(),
                "outputs": ["preview.html", "1280x720.png", "1440x900.png", "1920x1080.png",
                            "elements.json", "layout-warnings.json"],
                "coreLock": str(LOCK.relative_to(ROOT))}
    (output / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"snapshot={build_id}")
    print(f"output={output.relative_to(ROOT)}")
    print(f"renderer={metadata['chrome']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"form-preview: {exc}", file=sys.stderr)
        raise SystemExit(1)
