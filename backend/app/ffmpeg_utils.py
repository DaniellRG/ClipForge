from pathlib import Path
import glob, json, os, queue, re, shutil, subprocess, tempfile, threading

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _candidates(name):
    exe = name + (".exe" if os.name == "nt" else "")
    here = Path(__file__).resolve().parents[2]
    out = [here / "tools" / exe, here / "tools" / "bin" / exe]
    if os.name == "nt":
        la = os.getenv("LOCALAPPDATA", "")
        pf = [os.getenv("ProgramFiles", r"C:\Program Files"), os.getenv("ProgramFiles(x86)", r"C:\Program Files (x86)")]
        out += [Path(la) / "Microsoft" / "WinGet" / "Links" / exe, Path(r"C:\ffmpeg\bin") / exe, Path(os.path.expanduser("~")) / "scoop" / "shims" / exe,
                Path(r"C:\ProgramData\chocolatey\bin") / exe]
        out += [Path(p) / "ffmpeg" / "bin" / exe for p in pf]
        out += [Path(x) for x in glob.glob(str(Path(la) / "Microsoft" / "WinGet" / "Packages" / "*FFmpeg*" / "**" / "bin" / exe), recursive=True)]
    else:
        out += [Path("/usr/local/bin") / exe, Path("/opt/homebrew/bin") / exe, Path("/usr/bin") / exe]
    return out


def ffbin(name):
    env = os.getenv(name.upper() + "_PATH")
    if env and os.path.exists(env):
        return env
    w = shutil.which(name)
    if w:
        return w
    for c in _candidates(name):
        if c.exists():
            return str(c)
    return None


def require_tool(name):
    binary = ffbin(name)
    if not binary:
        raise RuntimeError(f"No se encontró {name}. Instalá FFmpeg y verificá que esté disponible en PATH.")
    return binary


def ensure_path():
    """Agrega la carpeta de FFmpeg al PATH del proceso (yt-dlp y otros la necesitan)."""
    f = ffbin("ffmpeg")
    if f:
        d = str(Path(f).parent)
        if d not in os.environ.get("PATH", ""):
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    return f


def check_tools():
    return {"ffmpeg": ffbin("ffmpeg"), "ffprobe": ffbin("ffprobe")}


def probe(path):
    p = subprocess.run([require_tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format",
                        "-show_streams", str(path)], capture_output=True, text=True, creationflags=NOWIN)
    if p.returncode != 0:
        raise RuntimeError("FFprobe no pudo leer el archivo: " + p.stderr[-300:])
    d = json.loads(p.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        au = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
        if not au:
            raise RuntimeError("El archivo no tiene video ni audio.")
        dur = d.get("format", {}).get("duration")
        return {"duration_ms": int(float(dur) * 1000) if dur not in (None, "N/A") else 0, "width": 0, "height": 0,
                "fps": 0, "has_audio": True, "vcodec": None, "pix_fmt": None, "format": d.get("format", {}).get("format_name", ""),
                "kind": "audio"}
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    rot = 0
    try:
        rot = int(v.get("tags", {}).get("rotate", 0))
    except Exception:
        pass
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = 0.0
    try:
        a, b = v.get("avg_frame_rate", "0/1").split("/")
        fps = float(a) / float(b) if float(b) else 0.0
    except Exception:
        pass
    dur = d.get("format", {}).get("duration") or v.get("duration")
    return {
        "duration_ms": int(float(dur) * 1000) if dur not in (None, "N/A") else 0,
        "width": w, "height": h, "fps": round(fps, 2),
        "has_audio": any(s.get("codec_type") == "audio" for s in d.get("streams", [])),
        "vcodec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"),
        "format": d.get("format", {}).get("format_name", ""), "kind": "video",
    }


def _cancelled():
    from .jobs import current_event
    event = current_event()
    return bool(event and event.is_set())


def run_capture(cmd, text=True):
    """subprocess.run(capture_output=True) that a job cancellation can interrupt.
    Never waits for pipe EOF after a kill: on Windows another process can keep the pipe open."""
    from .jobs import JobCancelled
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=text, creationflags=NOWIN)
    while True:
        try:
            out, errs = proc.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if _cancelled():
                proc.kill()
                try:
                    proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
                raise JobCancelled("Cancelado por el usuario")
    if _cancelled():
        raise JobCancelled("Cancelado por el usuario")
    return subprocess.CompletedProcess(cmd, proc.returncode, out, errs)


def run_ffmpeg(args, duration_s=None, on_progress=None, cwd=None):
    cmd = [require_tool("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1", "-nostats"] + args
    from .jobs import check_cancelled
    with tempfile.TemporaryFile() as errf:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf, text=True, cwd=cwd, creationflags=NOWIN)
        lines = queue.Queue()

        def reader():  # a separate reader so the loop below can stop without waiting for pipe EOF
            try:
                for line in proc.stdout:
                    lines.put(line)
            finally:
                lines.put(None)
        threading.Thread(target=reader, daemon=True).start()
        try:
            while True:
                check_cancelled()  # also reached when FFmpeg prints nothing for a long time
                try:
                    line = lines.get(timeout=0.2)
                except queue.Empty:
                    if proc.poll() is None:
                        continue
                    try:  # process ended: drain what is left, but do not wait forever for EOF
                        line = lines.get(timeout=0.5)
                    except queue.Empty:
                        break
                if line is None:
                    break
                m = re.match(r"out_time_(?:us|ms)=(\d+)", line.strip())
                if m and duration_s and on_progress:
                    on_progress(min(0.99, int(m.group(1)) / 1e6 / duration_s))
            proc.wait()
            check_cancelled()  # a killed process must report "cancelled", not "FFmpeg failed"
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        if proc.returncode != 0:
            errf.seek(0)
            raise RuntimeError("FFmpeg falló: " + errf.read().decode("utf-8", "ignore")[-600:])


def check_ffmpeg_result(proc, operation):
    if proc.returncode == 0:
        return
    stderr = proc.stderr or ""
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    detail = str(stderr).strip()[-600:]
    message = f"FFmpeg no pudo {operation}"
    raise RuntimeError(message + (f": {detail}" if detail else "."))


def silences(path, noise_db=-35, min_dur=0.5):
    """Devuelve lista de (inicio_s, fin_s) de silencios."""
    p = run_capture([require_tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                     f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"])
    check_ffmpeg_result(p, "detectar silencios")
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", p.stderr)]
    out = []
    for i, s in enumerate(starts):
        out.append((s, ends[i] if i < len(ends) else s + min_dur))
    return out
