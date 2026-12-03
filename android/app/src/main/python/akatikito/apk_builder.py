"""Zero-Gradle native Android WebView APK builder for HTML/CSS/JS games & web apps.

Compiles any web folder containing index.html into a signed, Android 11-15 compliant
.apk in ~3-5 seconds using the auto-discovered local JDK + Android SDK (aapt2, javac,
d8, zipalign, apksigner) with a persistent local keystore for seamless in-place updates.
"""
from __future__ import annotations

from contextlib import suppress
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from .toolchain_env import build_command_env
from .workspace import Workspace

_SKIP_DIRS = frozenset({
    ".git", ".akatikito", "node_modules", "__pycache__", ".venv", "venv",
    "apk_build", ".build", ".gradle", ".dart_tool", "build", "dist",
})
_SKIP_EXTS = frozenset({".apk", ".keystore", ".jks", ".idsig", ".bat", ".ps1"})
_ICON_SIZES = (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192))
_ORIENTATIONS = {"portrait", "landscape", "sensor", "unspecified"}


def _slug(text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "", str(text or "").lower())
    if not clean or clean[0].isdigit():
        clean = "app" + clean
    return clean[:28]


def _parse_ver_tuple(name: str) -> tuple[int, ...]:
    nums = [int(p) for p in re.findall(r"\d+", name)]
    return tuple(nums) if nums else (0,)


def _find_tool(directory: Path, stem: str) -> Path | None:
    exts = (".exe", ".bat", ".cmd", "") if os.name == "nt" else ("", ".sh")
    for ext in exts:
        cand = directory / f"{stem}{ext}"
        if cand.is_file():
            return cand
    return None


def _find_jdk_bin(env: dict[str, str], stem: str) -> Path | None:
    java_home = Path(env["JAVA_HOME"]) if env.get("JAVA_HOME") else None
    if java_home and (java_home / "bin").is_dir():
        found = _find_tool(java_home / "bin", stem)
        if found:
            return found
    w = shutil.which(stem, path=env.get("PATH"))
    return Path(w) if w else None


def discover_android_tools(ws: Workspace | None = None) -> tuple[dict[str, Path] | None, str]:
    """Locate javac, keytool, aapt2, d8, zipalign, apksigner, and android.jar."""
    env = build_command_env(ws)
    javac = _find_jdk_bin(env, "javac")
    keytool = _find_jdk_bin(env, "keytool")
    if not javac or not keytool:
        return None, "Δεν βρέθηκε τοπικό JDK (javac / keytool)."

    android_home = Path(env.get("ANDROID_HOME") or env.get("ANDROID_SDK_ROOT") or "")
    bt_root = android_home / "build-tools"
    pl_root = android_home / "platforms"
    if not bt_root.is_dir() or not pl_root.is_dir():
        return None, "Δεν βρέθηκε τοπικό Android SDK (build-tools / platforms)."

    bt_dirs = sorted((p for p in bt_root.iterdir() if p.is_dir()), key=lambda p: _parse_ver_tuple(p.name), reverse=True)
    pl_dirs = sorted((p for p in pl_root.iterdir() if p.is_dir()), key=lambda p: _parse_ver_tuple(p.name), reverse=True)
    android_jar = next((p / "android.jar" for p in pl_dirs if (p / "android.jar").is_file()), None)
    if not bt_dirs or not android_jar:
        return None, "Λείπουν τα Android build-tools ή το android.jar."

    bt = bt_dirs[0]
    bins = {name: _find_tool(bt, name) for name in ("aapt2", "d8", "zipalign", "apksigner")}
    missing = [k for k, v in bins.items() if v is None]
    if missing:
        return None, f"Λείπουν τα εργαλεία SDK: {', '.join(missing)} από το {bt}."
    return {"javac": javac, "keytool": keytool, "android_jar": android_jar, **bins}, ""


def _run_tool(cmd: list[str], env: dict[str, str], cwd: Path) -> tuple[bool, str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=False,
    )
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode == 0, out


def _ensure_keystore(keytool: Path, env: dict[str, str], cwd: Path) -> tuple[Path | None, str]:
    ks_dir = Path.home() / ".akatikito"
    ks_dir.mkdir(parents=True, exist_ok=True)
    ks_path = ks_dir / "android-debug.keystore"
    if ks_path.is_file():
        return ks_path, ""
    ok, out = _run_tool(
        [
            str(keytool), "-genkeypair", "-v",
            "-keystore", str(ks_path),
            "-storepass", "android",
            "-keypass", "android",
            "-alias", "akatikito",
            "-keyalg", "RSA",
            "-keysize", "2048",
            "-validity", "10000",
            "-dname", "CN=Akatikito,O=Akatikito,C=GR",
        ],
        env,
        cwd,
    )
    if not ok or not ks_path.is_file():
        return None, f"Αποτυχία δημιουργίας keystore: {out[-500:]}"
    return ks_path, ""


def _write_icons(res_dir: Path, src_dir: Path, icon_path: str) -> str:
    """Create launcher icons (resized PNG mipmaps if raster icon found, else crisp vector drawable)."""
    cand: Path | None = None
    if icon_path:
        p = (src_dir / icon_path).resolve()
        if p.is_file():
            cand = p
    if cand is None:
        for name in ("icon.png", "logo.png", "favicon.png", "app-icon.png"):
            p = src_dir / name
            if p.is_file():
                cand = p
                break
    if cand is not None and cand.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        with suppress(OSError, ImportError, ValueError):
            from PIL import Image

            with Image.open(cand) as img:
                rgba = img.convert("RGBA")
                for density, px in _ICON_SIZES:
                    out_dir = res_dir / f"mipmap-{density}"
                    out_dir.mkdir(parents=True, exist_ok=True)
                    rgba.resize((px, px), Image.Resampling.LANCZOS).save(out_dir / "ic_launcher.png", "PNG")
            return "@mipmap/ic_launcher"

    drw = res_dir / "drawable"
    drw.mkdir(parents=True, exist_ok=True)
    (drw / "ic_launcher.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:width="108dp" android:height="108dp"\n'
        '    android:viewportWidth="108" android:viewportHeight="108">\n'
        '  <path android:fillColor="#1E293B" android:pathData="M18,0h72a18,18 0 0,1 18,18v72a18,18 0 0,1 -18,18h-72a18,18 0 0,1 -18,-18v-72a18,18 0 0,1 18,-18z"/>\n'
        '  <path android:fillColor="#38BDF8" android:pathData="M54,22L82,78H67L61,65H47L41,78H26L54,22ZM54,40L49,54H59L54,40Z"/>\n'
        '</vector>\n',
        encoding="utf-8",
    )
    return "@drawable/ic_launcher"


def _manifest_xml(
    pkg: str,
    app_name: str,
    version_code: int,
    version_name: str,
    orientation: str,
    icon_ref: str,
    permissions: list[str] | None = None,
) -> str:
    ori_attr = f' android:screenOrientation="{orientation}"' if orientation != "unspecified" else ""
    safe_name = xml_escape(app_name, {'"': "&quot;"})
    safe_ver = xml_escape(version_name, {'"': "&quot;"})
    perm_lines = []
    for raw in permissions or []:
        p = str(raw or "").strip().upper()
        if not p:
            continue
        full = p if "." in p else f"android.permission.{p}"
        if re.fullmatch(r"[A-Za-z0-9_.]+", full):
            perm_lines.append(f'  <uses-permission android:name="{full}"/>')
    perms_block = ("\n".join(perm_lines) + "\n") if perm_lines else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<manifest xmlns:android="http://schemas.android.com/apk/res/android"\n'
        f'    package="{pkg}" android:versionCode="{version_code}" android:versionName="{safe_ver}">\n'
        '  <uses-sdk android:minSdkVersion="24" android:targetSdkVersion="34"/>\n'
        f'{perms_block}'
        f'  <application android:label="{safe_name}" android:icon="{icon_ref}" android:hardwareAccelerated="true"\n'
        '      android:theme="@android:style/Theme.Black.NoTitleBar.Fullscreen">\n'
        f'    <activity android:name=".MainActivity" android:exported="true"{ori_attr}\n'
        '        android:configChanges="orientation|screenSize|screenLayout|keyboardHidden|smallestScreenSize">\n'
        '      <intent-filter>\n'
        '        <action android:name="android.intent.action.MAIN"/>\n'
        '        <category android:name="android.intent.category.LAUNCHER"/>\n'
        '      </intent-filter>\n'
        '    </activity>\n'
        '  </application>\n'
        '</manifest>\n'
    )


def _main_activity_java(pkg: str, fullscreen: bool) -> str:
    immersive_call = "applyImmersive();" if fullscreen else ""
    return f"""package {pkg};

import android.app.Activity;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;

public class MainActivity extends Activity {{
    private static final String VIRTUAL_HOST = "appassets.local";
    private static final Map<String, String> MIME = new HashMap<>();
    static {{
        MIME.put("html", "text/html"); MIME.put("htm", "text/html");
        MIME.put("js", "application/javascript"); MIME.put("mjs", "application/javascript");
        MIME.put("css", "text/css"); MIME.put("json", "application/json");
        MIME.put("svg", "image/svg+xml"); MIME.put("png", "image/png");
        MIME.put("jpg", "image/jpeg"); MIME.put("jpeg", "image/jpeg");
        MIME.put("gif", "image/gif"); MIME.put("webp", "image/webp");
        MIME.put("ico", "image/x-icon"); MIME.put("mp3", "audio/mpeg");
        MIME.put("ogg", "audio/ogg"); MIME.put("wav", "audio/wav");
        MIME.put("woff", "font/woff"); MIME.put("woff2", "font/woff2");
        MIME.put("ttf", "font/ttf"); MIME.put("wasm", "application/wasm");
        MIME.put("txt", "text/plain");
    }}

    private WebView webView;
    private long lastBackMs = 0L;

    @Override
    protected void onCreate(Bundle savedInstanceState) {{
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        if (Build.VERSION.SDK_INT >= 28) {{
            WindowManager.LayoutParams lp = getWindow().getAttributes();
            lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(lp);
        }}
        {immersive_call}
        webView = new WebView(this);
        webView.setBackgroundColor(Color.BLACK);
        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient() {{
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {{
                Uri uri = req.getUrl();
                if (uri != null && VIRTUAL_HOST.equals(uri.getHost())) {{
                    String path = uri.getPath();
                    if (path == null || path.isEmpty() || "/".equals(path)) path = "/index.html";
                    if (path.startsWith("/")) path = path.substring(1);
                    try {{
                        InputStream is = getAssets().open(path);
                        return new WebResourceResponse(mimeFor(path), "UTF-8", is);
                    }} catch (Exception ignored) {{
                        return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found", null, null);
                    }}
                }}
                return super.shouldInterceptRequest(view, req);
            }}
        }});
        setContentView(webView);
        webView.loadUrl("https://" + VIRTUAL_HOST + "/index.html");
    }}

    private static String mimeFor(String path) {{
        int dot = path.lastIndexOf('.');
        if (dot >= 0 && dot + 1 < path.length()) {{
            String m = MIME.get(path.substring(dot + 1).toLowerCase());
            if (m != null) return m;
        }}
        return "application/octet-stream";
    }}

    private void applyImmersive() {{
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
        if (Build.VERSION.SDK_INT >= 30) {{
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) {{
                c.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }}
        }} else {{
            getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
            );
        }}
    }}

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {{
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) {{ {immersive_call} }}
    }}

    @Override
    protected void onPause() {{
        super.onPause();
        if (webView != null) {{ webView.onPause(); webView.pauseTimers(); }}
    }}

    @Override
    protected void onResume() {{
        super.onResume();
        if (webView != null) {{ webView.resumeTimers(); webView.onResume(); }}
    }}

    @Override
    public void onBackPressed() {{
        if (webView != null && webView.canGoBack()) {{
            webView.goBack();
            return;
        }}
        long now = System.currentTimeMillis();
        if (now - lastBackMs < 2000L) {{
            super.onBackPressed();
        }} else {{
            lastBackMs = now;
            Toast.makeText(this, "Πάτα ξανά Πίσω για έξοδο", Toast.LENGTH_SHORT).show();
        }}
    }}
}}
"""


def _pack_unsigned_apk(base_apk: Path, dex_dir: Path, src_dir: Path, out_apk: Path) -> int:
    """Merge aapt2 base.apk + classes*.dex + web assets, preserving resources.arsc uncompressed."""
    asset_count = 0
    with zipfile.ZipFile(base_apk, "r") as zin, zipfile.ZipFile(out_apk, "w") as zout:
        for info in zin.infolist():
            compress = zipfile.ZIP_STORED if info.filename == "resources.arsc" else zipfile.ZIP_DEFLATED
            zout.writestr(info.filename, zin.read(info.filename), compress_type=compress)
        for dex_file in sorted(dex_dir.glob("*.dex")):
            zout.write(dex_file, arcname=dex_file.name, compress_type=zipfile.ZIP_DEFLATED)
        for root_str, dirs, files in os.walk(src_dir):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
            cur = Path(root_str)
            for fname in files:
                fpath = cur / fname
                if fname.startswith(".") or fpath.suffix.lower() in _SKIP_EXTS:
                    continue
                rel = fpath.relative_to(src_dir).as_posix()
                zout.write(fpath, arcname=f"assets/{rel}", compress_type=zipfile.ZIP_DEFLATED)
                asset_count += 1
    return asset_count


def _compile_and_sign_apk(
    tools: dict[str, Path],
    env: dict[str, str],
    stage: Path,
    src_dir: Path,
    pkg: str,
    final_apk: Path,
) -> tuple[int, str]:
    res_zip = stage / "res.zip"
    base_apk = stage / "base.apk"
    gen_dir = stage / "gen"
    cls_dir = stage / "classes"
    dex_dir = stage / "dex"
    for d in (gen_dir, cls_dir, dex_dir):
        d.mkdir(parents=True, exist_ok=True)

    ok, out = _run_tool([str(tools["aapt2"]), "compile", "--dir", str(stage / "res"), "-o", str(res_zip)], env, stage)
    if not ok:
        return 0, f"ΣΦΑΛΜΑ aapt2 compile:\n{out[-1200:]}"

    ok, out = _run_tool([
        str(tools["aapt2"]), "link", "-I", str(tools["android_jar"]),
        "--manifest", str(stage / "AndroidManifest.xml"),
        "--java", str(gen_dir), "-o", str(base_apk), str(res_zip),
    ], env, stage)
    if not ok:
        return 0, f"ΣΦΑΛΜΑ aapt2 link:\n{out[-1200:]}"

    java_files = [str(p) for p in (stage / "src").rglob("*.java")] + [str(p) for p in gen_dir.rglob("*.java")]
    ok, out = _run_tool([
        str(tools["javac"]), "--release", "8", "-encoding", "UTF-8",
        "-cp", str(tools["android_jar"]), "-d", str(cls_dir), *java_files,
    ], env, stage)
    if not ok:
        return 0, f"ΣΦΑΛΜΑ javac:\n{out[-1200:]}"

    class_files = [str(p) for p in cls_dir.rglob("*.class")]
    ok, out = _run_tool([
        str(tools["d8"]), "--min-api", "24", "--lib", str(tools["android_jar"]),
        "--output", str(dex_dir), *class_files,
    ], env, stage)
    if not ok:
        return 0, f"ΣΦΑΛΜΑ d8:\n{out[-1200:]}"

    unsigned_apk = stage / "unsigned.apk"
    aligned_apk = stage / "aligned.apk"
    asset_count = _pack_unsigned_apk(base_apk, dex_dir, src_dir, unsigned_apk)

    ok, out = _run_tool([str(tools["zipalign"]), "-f", "-p", "4", str(unsigned_apk), str(aligned_apk)], env, stage)
    if not ok:
        return 0, f"ΣΦΑΛΜΑ zipalign:\n{out[-1200:]}"

    ks_path, ks_err = _ensure_keystore(tools["keytool"], env, stage)
    if ks_err or ks_path is None:
        return 0, ks_err

    final_apk.parent.mkdir(parents=True, exist_ok=True)
    ok, out = _run_tool([
        str(tools["apksigner"]), "sign",
        "--ks", str(ks_path), "--ks-pass", "pass:android", "--key-pass", "pass:android",
        "--out", str(final_apk), str(aligned_apk),
    ], env, stage)
    if not ok or not final_apk.is_file():
        return 0, f"ΣΦΑΛΜΑ apksigner sign:\n{out[-1200:]}"

    ok, out = _run_tool([str(tools["apksigner"]), "verify", str(final_apk)], env, stage)
    if not ok:
        return 0, f"ΣΦΑΛΜΑ apksigner verify:\n{out[-1200:]}"
    return asset_count, ""


def _normalize_apk_opts(
    ws: Workspace,
    src_dir: Path,
    app_name: str,
    package_id: str,
    orientation: str,
    version_name: str,
    version_code: int,
    output_apk: str,
) -> tuple[str, str, str, str, int, Path]:
    app_label = str(app_name or src_dir.name or "Akatikito App").strip()
    slug = _slug(app_label)
    pkg = str(package_id or f"com.akatikito.{slug}").strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+", pkg):
        pkg = f"com.akatikito.{slug}"
    ori = str(orientation or "portrait").strip().lower()
    if ori not in _ORIENTATIONS:
        ori = "portrait"
    try:
        vcode = max(1, int(version_code or 1))
    except (TypeError, ValueError):
        vcode = 1
    vname = str(version_name or "1.0.0").strip() or "1.0.0"
    final_apk = ws.resolve(output_apk) if str(output_apk or "").strip() else (src_dir / f"{slug}.apk")
    return app_label, pkg, ori, vname, vcode, final_apk


def _detect_project_mode(src_dir: Path, mode: str) -> str:
    m = str(mode or "auto").strip().lower()
    if m in ("web", "native_java", "flutter"):
        return m
    if (src_dir / "pubspec.yaml").is_file():
        return "flutter"
    has_manifest = (src_dir / "AndroidManifest.xml").is_file() or (src_dir / "app" / "src" / "main" / "AndroidManifest.xml").is_file()
    if has_manifest and any(src_dir.rglob("*.java")):
        return "native_java"
    if (src_dir / "index.html").is_file():
        return "web"
    return "unknown"


def _build_flutter_apk_bg(ws: Workspace, src_dir: Path) -> str:
    from .bg_processes import start_background_process

    rel_dir = ws.relative(src_dir)
    cwd = "" if src_dir == ws.root else rel_dir
    res = start_background_process(ws, "flutter build apk --release", label=f"APK build ({src_dir.name})", cwd=cwd)
    if res.startswith(("ΑΠΟΡΡΙΨΗ", "ΣΦΑΛΜΑ")):
        return res
    return (
        f"{res}\n"
        f"- Τύπος: Flutter Release APK (τρέχει στο παρασκήνιο χωρίς να μπλοκάρει το chat).\n"
        f"- Έλεγξε πρόοδο με `read_background_process` · τελικό αρχείο: `{rel_dir}/build/app/outputs/flutter-apk/app-release.apk`."
    )


def _build_native_java_apk(
    ws: Workspace,
    src_dir: Path,
    tools: dict[str, Path],
    app_label: str,
    final_apk: Path,
) -> str:
    manifest = src_dir / "AndroidManifest.xml"
    if not manifest.is_file():
        manifest = src_dir / "app" / "src" / "main" / "AndroidManifest.xml"
    if not manifest.is_file():
        return f"ΣΦΑΛΜΑ: δεν βρέθηκε AndroidManifest.xml μέσα στο '{ws.relative(src_dir)}'."

    base_dir = manifest.parent
    env = build_command_env(ws)
    with tempfile.TemporaryDirectory(prefix="akatikito-native-apk-") as tmp:
        stage = Path(tmp)
        shutil.copy2(manifest, stage / "AndroidManifest.xml")
        res_src = base_dir / "res"
        if res_src.is_dir():
            shutil.copytree(res_src, stage / "res")
        else:
            (stage / "res").mkdir(parents=True, exist_ok=True)
            _write_icons(stage / "res", src_dir, "")
        java_dst = stage / "src"
        java_dst.mkdir(parents=True, exist_ok=True)
        java_root = base_dir / "java" if (base_dir / "java").is_dir() else (base_dir / "src" if (base_dir / "src").is_dir() else base_dir)
        copied = 0
        for jf in java_root.rglob("*.java"):
            if any(p in _SKIP_DIRS for p in jf.parts):
                continue
            rel = jf.relative_to(java_root)
            dst = java_dst / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(jf, dst)
            copied += 1
        if copied == 0:
            return f"ΣΦΑΛΜΑ: δεν βρέθηκαν αρχεία .java μέσα στο '{ws.relative(src_dir)}'."
        assets_dir = base_dir / "assets" if (base_dir / "assets").is_dir() else (stage / "_empty_assets")
        assets_dir.mkdir(parents=True, exist_ok=True)
        asset_count, build_err = _compile_and_sign_apk(tools, env, stage, assets_dir, app_label, final_apk)
        if build_err:
            return build_err

    size_kb = round(final_apk.stat().st_size / 1024, 1)
    return (
        f"ΕΓΙΝΕ: δημιουργήθηκε και επαληθεύτηκε το Native Java Android APK `{ws.relative(final_apk)}` ({size_kb} KB)\n"
        f"- Πηγαία αρχεία Java: {copied} · Assets: {asset_count} · Υπογραφή: apksigner verified"
    )


def build_web_apk(
    ws: Workspace,
    project_dir: str = "",
    app_name: str = "",
    package_id: str = "",
    orientation: str = "portrait",
    fullscreen: bool = True,
    version_name: str = "1.0.0",
    version_code: int = 1,
    icon_path: str = "",
    output_apk: str = "",
    mode: str = "auto",
    permissions: list[str] | None = None,
) -> str:
    """Build a signed Android APK (auto-detects HTML/JS WebView, Native Java, or Flutter)."""
    src_dir = ws.resolve(project_dir) if str(project_dir or "").strip() else ws.root
    if not src_dir.is_dir():
        return f"ΣΦΑΛΜΑ: ο φάκελος '{project_dir}' δεν υπάρχει."

    resolved_mode = _detect_project_mode(src_dir, mode)
    if resolved_mode == "unknown":
        return f"ΣΦΑΛΜΑ: δεν βρέθηκε index.html, pubspec.yaml ή AndroidManifest.xml + .java μέσα στο '{ws.relative(src_dir)}'."
    if resolved_mode == "flutter":
        return _build_flutter_apk_bg(ws, src_dir)

    tools, err = discover_android_tools(ws)
    if err or tools is None:
        return f"ΣΦΑΛΜΑ: {err}"

    app_label, pkg, ori, vname, vcode, final_apk = _normalize_apk_opts(
        ws, src_dir, app_name, package_id, orientation, version_name, version_code, output_apk
    )
    if resolved_mode == "native_java":
        return _build_native_java_apk(ws, src_dir, tools, app_label, final_apk)
    if not (src_dir / "index.html").is_file():
        return f"ΣΦΑΛΜΑ: δεν βρέθηκε index.html μέσα στο '{ws.relative(src_dir)}'."

    env = build_command_env(ws)
    with tempfile.TemporaryDirectory(prefix="akatikito-apk-") as tmp:
        stage = Path(tmp)
        res_dir = stage / "res"
        res_dir.mkdir(parents=True, exist_ok=True)
        icon_ref = _write_icons(res_dir, src_dir, str(icon_path or "").strip())
        (stage / "AndroidManifest.xml").write_text(
            _manifest_xml(pkg, app_label, vcode, vname, ori, icon_ref, permissions=permissions),
            encoding="utf-8",
        )
        pkg_dir = stage / "src" / Path(*pkg.split("."))
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / "MainActivity.java").write_text(
            _main_activity_java(pkg, bool(fullscreen)), encoding="utf-8"
        )
        asset_count, build_err = _compile_and_sign_apk(tools, env, stage, src_dir, pkg, final_apk)
        if build_err:
            return build_err

    size_kb = round(final_apk.stat().st_size / 1024, 1)
    rel_out = ws.relative(final_apk)
    return (
        f"ΕΓΙΝΕ: δημιουργήθηκε και επαληθεύτηκε το Android APK `{rel_out}` ({size_kb} KB)\n"
        f"- Εφαρμογή: {app_label} (`{pkg}`, v{vname} / code {vcode})\n"
        f"- Προσανατολισμός: {ori} · Fullscreen: {'Ναι' if fullscreen else 'Όχι'} · Assets: {asset_count} αρχεία\n"
        f"- Υπογραφή: apksigner verified (σταθερό keystore για μελλοντικά updates)"
    )


APK_BUILDER_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "build_web_apk",
            "description": (
                "Build a signed, verified Android .apk automatically detecting project type: "
                "(1) HTML/CSS/JS web app/game -> 3-5s native WebView APK (zero Gradle), "
                "(2) Native Android Java (AndroidManifest.xml + .java) -> 3-5s direct SDK APK (zero Gradle), "
                "(3) Flutter (pubspec.yaml) -> non-blocking background `flutter build apk --release`."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "project_dir": {"type": "string", "description": "Workspace-relative project folder (default: workspace root)"},
                    "mode": {"type": "string", "enum": ["auto", "web", "native_java", "flutter"], "description": "Build mode (default: auto)"},
                    "app_name": {"type": "string", "description": "Display name of the Android app"},
                    "package_id": {"type": "string", "description": "Optional Android package id (e.g. com.akatikito.mygame)"},
                    "orientation": {"type": "string", "enum": ["portrait", "landscape", "sensor", "unspecified"]},
                    "fullscreen": {"type": "boolean", "description": "Immersive fullscreen mode (default true)"},
                    "version_name": {"type": "string", "description": "Version name (default 1.0.0)"},
                    "version_code": {"type": "integer", "description": "Integer version code (default 1)"},
                    "icon_path": {"type": "string", "description": "Optional path to PNG/JPG/WebP icon relative to project_dir"},
                    "output_apk": {"type": "string", "description": "Optional workspace-relative output .apk path"},
                    "permissions": {"type": "array", "items": {"type": "string"}, "description": "Optional Android permissions (e.g. ['INTERNET', 'VIBRATE'])"},
                },
                "required": [],
            },
        },
    }
]

APK_BUILDER_HANDLERS = {"build_web_apk": build_web_apk}
